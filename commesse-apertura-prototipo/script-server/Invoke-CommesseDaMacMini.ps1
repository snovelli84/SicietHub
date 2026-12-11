#Requires -Version 7.4
<#
.SYNOPSIS
    Crea cartelle, gruppi AD e permessi delle commesse aperte dal nuovo sistema (SICIET Commesse sul Mac mini).

.DESCRIPTION
    Fase NUOVA e SEPARATA: non tocca la lista SharePoint, non tocca le commesse gestite da Invoke-CommesseSync.ps1
    e non manda email (le manda il Mac mini). Usa le funzioni già provate di modules\Commesse.psm1.

    Ogni giro (consigliato: ogni 5 minuti):
      1. chiede al Mac mini le richieste (GET /api/richieste, con la chiave);
      2. per ogni commessa principale «in coda» controlla le regole, crea la cartella, i gruppi CMnnnn_*,
         i permessi, scarica il PDF del verbale in 01_Amm e copia lì i documenti allegati nel portale (offerte, ordini…);
      3. per le commesse già create, riallinea i membri dei gruppi se il team è cambiato
         e salva il nuovo PDF del verbale se c'è una nuova revisione;
      4. risponde al Mac mini con l'esito (POST /api/esito/<codice>).

    Regole di sicurezza:
      - SENZA -Applica non cambia NIENTE: scrive nel log cosa farebbe.
      - Se il Mac mini non risponde, o la risposta non è un elenco, esce senza fare nulla.
        Un elenco vuoto o assente NON toglie mai nulla: lo script aggiunge e allinea, non cancella commesse.
      - Lavora solo sulle commesse che il Mac mini gli indica; le altre non le vede.
      - Si ferma su una commessa se: il codice non è del tipo S2055, il capo non è in R_CapiCommessa,
        la cartella per quel numero esiste già, o esistono già gruppi CMnnnn_* (commessa del vecchio sistema).
      - Il percorso della cartella deve restare dentro RootPath e il nome non può essere vuoto.
      - Le VARIANTI (S2055Q01...) creano una cartella vuota in 10_Com_Var della madre e i gruppi CMnnnn_Q01_RW/_R; solo se la madre è stata creata da questo script.

.PARAMETER ConfigPath
    Configurazione principale (produzione o TEST), la stessa di Invoke-CommesseSync.ps1.

.PARAMETER MacMiniConfigPath
    Configurazione del collegamento al Mac mini (indirizzo, file della chiave).

.PARAMETER Applica
    Esegue davvero. Senza questo parametro è solo una simulazione.

.EXAMPLE
    pwsh -File Invoke-CommesseDaMacMini.ps1 -ConfigPath .\config\Commesse.TEST.psd1            # simulazione su TEST
    pwsh -File Invoke-CommesseDaMacMini.ps1 -ConfigPath .\config\Commesse.TEST.psd1 -Applica   # esecuzione su TEST
#>
[CmdletBinding()]
param(
    [string]$ConfigPath = (Join-Path $PSScriptRoot 'config\Commesse.config.psd1'),
    [string]$MacMiniConfigPath = (Join-Path $PSScriptRoot 'config\Commesse.MacMini.psd1'),
    [switch]$Applica
)

$ErrorActionPreference = 'Stop'

# Un'esecuzione alla volta, separata per configurazione
$mutexName = 'CommesseMacMini_' + [IO.Path]::GetFileNameWithoutExtension($ConfigPath)
try   { $mutex = [System.Threading.Mutex]::new($false, "Global\$mutexName") }
catch { $mutex = [System.Threading.Mutex]::new($false, "Local\$mutexName") }
if (-not $mutex.WaitOne(0)) { Write-Host 'Un''altra esecuzione è in corso, esco.'; exit 0 }

try {
    Import-Module ActiveDirectory -ErrorAction Stop
    Import-Module (Join-Path $PSScriptRoot 'modules\Commesse.psm1') -Force -ErrorAction Stop

    $cfg = Import-CommesseConfig -Path $ConfigPath
    $mm  = Import-PowerShellDataFile -Path $MacMiniConfigPath
    # Struttura cartelle delle commesse nuove (il modulo legge la stessa tabella $cfg: vale solo in questo processo)
    if (-not $mm.Cartelle -or @($mm.Cartelle).Count -lt 1) { throw 'Cartelle mancanti in Commesse.MacMini.psd1' }
    $cfg.Folders = @($mm.Cartelle)
    # Parametri AD del modulo (es. controller di dominio): Get-AdParams non è esportata, la si chiama dentro il modulo
    $adp = & (Get-Module Commesse) { Get-AdParams }
    $modo = if ($Applica) { 'APPLICA' } else { 'SIMULAZIONE' }
    Write-CmLog "=== Avvio fase Mac mini ($modo) ==="

    # -----------------------------------------------------------------
    #  COLLEGAMENTO AL MAC MINI
    # -----------------------------------------------------------------
    if (-not (Test-Path -LiteralPath $mm.KeyFile)) { throw "File della chiave non trovato: $($mm.KeyFile)" }
    $chiave = (Get-Content -LiteralPath $mm.KeyFile -Raw).Trim()
    if (-not $chiave) { throw 'File della chiave vuoto' }

    function Invoke-Mm([string]$Metodo, [string]$Percorso, $Corpo = $null, [switch]$Binario) {
        $p = @{
            Uri        = ($mm.BaseUrl.TrimEnd('/') + $Percorso)
            Method     = $Metodo
            Headers    = @{ 'X-Chiave' = $chiave }
            TimeoutSec = [int]($mm.TimeoutSec ?? 30)
        }
        if ($null -ne $Corpo) {
            $p['Body'] = [Text.Encoding]::UTF8.GetBytes(($Corpo | ConvertTo-Json -Depth 5 -Compress))
            $p['ContentType'] = 'application/json; charset=utf-8'
        }
        if ($Binario) {
            $tmp = [IO.Path]::GetTempFileName()
            try { Invoke-WebRequest @p -OutFile $tmp | Out-Null; return [IO.File]::ReadAllBytes($tmp) }
            finally { Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue }
        }
        return Invoke-RestMethod @p
    }

    function Save-MmFile([string]$Percorso, [string]$File) {
        Invoke-WebRequest -Uri ($mm.BaseUrl.TrimEnd('/') + $Percorso) -Method GET -Headers @{ 'X-Chiave' = $chiave } `
            -TimeoutSec ([int]($mm.TimeoutSec ?? 30) * 10) -OutFile $File | Out-Null
    }

    # Se il Mac mini non risponde o risponde in modo strano: nessuna modifica, nessun errore.
    try { $risposta = Invoke-Mm 'GET' '/api/richieste' }
    catch { Write-CmLog "Mac mini non raggiungibile ($($_.Exception.Message)): non cambio nulla." 'WARN'; exit 0 }
    if ($null -eq $risposta) { $richieste = @() }
    elseif ($risposta -is [array]) { $richieste = @($risposta) }
    elseif ($risposta -is [pscustomobject] -and $risposta.PSObject.Properties['codice']) { $richieste = @($risposta) }   # un solo elemento
    else { Write-CmLog 'Risposta del Mac mini non riconosciuta: non cambio nulla.' 'WARN'; exit 0 }

    if ($richieste.Count -eq 0) { Write-CmLog 'Nessuna richiesta.'; exit 0 }
    $massimo = [int]($mm.MaxRichiesteAlGiro ?? 10)
    if ($richieste.Count -gt $massimo) { Write-CmLog "Troppe richieste in un giro ($($richieste.Count) > $massimo): ne elaboro solo $massimo." 'WARN'; $richieste = @($richieste | Select-Object -First $massimo) }

    # -----------------------------------------------------------------
    #  STATO LOCALE (file separato da quello dello script principale)
    # -----------------------------------------------------------------
    $fileStato = Join-Path $cfg.StatePath 'macmini-state.json'
    function Get-MmState {
        if (Test-Path -LiteralPath $fileStato) { return (Get-Content -LiteralPath $fileStato -Raw | ConvertFrom-Json -AsHashtable) }
        return @{}
    }
    function Save-MmState([hashtable]$S) {
        $tmp = "$fileStato.tmp"
        $S | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $tmp -Encoding utf8
        Move-Item -LiteralPath $tmp -Destination $fileStato -Force
    }
    $stato = Get-MmState

    function Send-Esito([string]$Codice, [string]$Esito, [string]$Testo) {
        # Una sola risposta per lo stesso esito: non si ripete a ogni giro.
        $s = $stato[$Codice]
        if ($s -and $s.UltimoEsito -eq "$Esito|$Testo") { return }
        if ($Applica) {
            try { Invoke-Mm 'POST' "/api/esito/$Codice" @{ stato = $Esito; testo = $Testo } | Out-Null }
            catch { Write-CmLog "Esito di $Codice non inviato: $($_.Exception.Message)" 'WARN'; return }
            if (-not $stato.ContainsKey($Codice)) { $stato[$Codice] = @{} }
            $stato[$Codice].UltimoEsito = "$Esito|$Testo"
            Save-MmState $stato
        } else { Write-CmLog "[simulazione] esito $Codice -> $Esito : $Testo" }
    }

    # -----------------------------------------------------------------
    #  FUNZIONI
    # -----------------------------------------------------------------
    function Get-SamDi($Richiesta, [string]$Nome) {
        # L'utenza del dominio per un nome, come l'ha risolta il Mac mini. Vuoto se non trovata.
        if (-not $Nome -or -not $Richiesta.persone) { return $null }
        $prop = $Richiesta.persone.PSObject.Properties[$Nome]
        if (-not $prop -or -not $prop.Value) { return $null }
        $u = Get-ADUser -Filter "SamAccountName -eq '$($prop.Value -replace "'", "''")'" -Properties Enabled @adp
        if ($u -and $u.Enabled) { return [string]$u.SamAccountName }
        return $null
    }

    function Send-EsitoTeam($Richiesta) {
        # Dice al Mac mini chi del team è stato messo nei gruppi e chi non è stato trovato nel dominio (la scheda lo mostra).
        if (-not $Applica) { return }
        $presi = [System.Collections.Generic.List[string]]::new(); $mancanti = [System.Collections.Generic.List[string]]::new()
        foreach ($x in @($Richiesta.dati.team)) {
            if (Get-SamDi $Richiesta ([string]$x.p)) { $presi.Add([string]$x.p) } else { $mancanti.Add([string]$x.p) }
        }
        try { Invoke-Mm 'POST' "/api/esito-team/$($Richiesta.codice)" @{ rev = [int]$Richiesta.team_rev; presi = @($presi); mancanti = @($mancanti) } | Out-Null }
        catch { Write-CmLog "Esito team di $($Richiesta.codice) non inviato: $($_.Exception.Message)" 'WARN' }
    }

    function Get-Gente($Richiesta, [System.Collections.Generic.List[string]]$Avvisi) {
        $d = $Richiesta.dati
        $capo = Get-SamDi $Richiesta $d.capo
        $rw = [System.Collections.Generic.List[string]]::new(); $r = [System.Collections.Generic.List[string]]::new(); $eco = @{}
        foreach ($x in @($d.team)) {
            $sam = Get-SamDi $Richiesta $x.p
            if (-not $sam) { $Avvisi.Add("utente $($x.p) non trovato o disabilitato nel dominio"); continue }
            if ($sam -eq $capo) { continue }
            if ($x.a -eq 'RW') { $rw.Add($sam) } else { $r.Add($sam) }
            if ($x.eco) { $eco[$sam] = $true }
        }
        $rwU = @($rw | Sort-Object -Unique)
        $rU  = @($r | Where-Object { $_ -notin $rwU } | Sort-Object -Unique)
        return @{
            Capo   = $capo
            TeamRW = $rwU
            TeamR  = $rU
            EcoRW  = @($rwU | Where-Object { $eco.ContainsKey($_) })
            EcoR   = @($rU  | Where-Object { $eco.ContainsKey($_) })
        }
    }

    function Sync-Gruppi([int]$Numero, [string]$Nome, [hashtable]$Gente) {
        $g = Get-CommessaGroupNames -Numero $Numero
        foreach ($k in $g.Keys) { [void](Confirm-CmAdGroup -Name $g[$k] -Description "Commessa $Nome ($k)") }
        foreach ($k in 'Capo', 'TeamRW', 'TeamR', 'EcoRW', 'EcoR') {
            $voluti = @(if ($k -eq 'Capo') { $Gente.Capo } else { $Gente[$k] })   # @(if…) : un elenco vuoto non diventa $null
            [void](Sync-CmGroupMembers -GroupName $g[$k] -DesiredSam $voluti)
        }
    }

    function Save-Verbale([string]$Codice, [string]$Cartella, [int]$Numero, [int]$Rev) {
        # Un problema qui non blocca la commessa: la cartella e i permessi ci sono comunque.
        $amm = Join-Path $Cartella '01_Amm'
        $file = Join-Path $amm ('Verbale apertura commessa {0} Rev {1}.pdf' -f $Numero, $Rev)
        if (Test-Path -LiteralPath $file) { return $null }
        try {
            $byte = Invoke-Mm 'GET' "/api/verbale/$Codice.pdf" -Binario
            if (-not $byte -or $byte.Length -lt 1000 -or [Text.Encoding]::ASCII.GetString($byte, 0, 4) -ne '%PDF') { throw 'il file ricevuto non è un PDF' }
            [IO.File]::WriteAllBytes($file, $byte)
            Write-CmLog "Verbale salvato: $file" 'CHANGE'
            return $file
        } catch {
            Write-CmLog "Verbale di $Codice non salvato: $($_.Exception.Message)" 'WARN'
            return $null
        }
    }


    function Copia-Allegati($Rich, [string]$CartellaCommessa, [string]$Prefisso = '') {
        # I documenti allegati nel portale (offerte, ordini…) vanno in 01_Amm. Un problema qui non blocca la commessa:
        # il documento resta «in attesa» sul Mac mini e si riprova al giro dopo.
        $lista = @($Rich.allegati | Where-Object { $_ -and -not $_.copiato_il })
        if (-not $lista.Count) { return }
        $amm = Join-Path $CartellaCommessa '01_Amm'
        if (-not (Test-Path -LiteralPath $amm)) { Write-CmLog "$($Rich.codice) : 01_Amm non trovata in $CartellaCommessa, documenti non copiati." 'WARN'; return }
        $base = [IO.Path]::GetFullPath($amm).TrimEnd('\') + '\'
        foreach ($a in $lista) {
            $dest = $null
            try {
                $nome = ([string]$a.nome -replace '[\\/:*?"<>|\x00-\x1f]', '_').Trim(' ', '.')
                if (-not $nome) { throw 'nome del documento vuoto' }
                if ($a.tipo -and $a.tipo -ne 'Altro' -and -not $nome.StartsWith([string]$a.tipo, [StringComparison]::OrdinalIgnoreCase)) { $nome = "$($a.tipo) - $nome" }
                $nome = "$Prefisso$nome"
                $dest = Join-Path $amm $nome
                if (-not [IO.Path]::GetFullPath($dest).StartsWith($base, [StringComparison]::OrdinalIgnoreCase)) { throw "percorso fuori da 01_Amm: $dest" }
                # già lì con la stessa dimensione (giro interrotto prima della risposta): basta confermare
                $gia = (Test-Path -LiteralPath $dest) -and ((Get-Item -LiteralPath $dest).Length -eq [int64]$a.dimensione)
                if (-not $gia) {
                    $n = 2
                    while (Test-Path -LiteralPath $dest) {
                        $dest = Join-Path $amm ('{0} ({1}){2}' -f [IO.Path]::GetFileNameWithoutExtension($nome), $n, [IO.Path]::GetExtension($nome)); $n++
                    }
                    if (-not $Applica) { Write-CmLog "[simulazione] $($Rich.codice) : copierei il documento '$($a.nome)' in $dest."; continue }
                    $tmp = "$dest.tmp"
                    Save-MmFile "/api/allegato/$($a.id)" $tmp          # direttamente su file: i documenti possono essere grandi
                    $ricevuti = (Get-Item -LiteralPath $tmp).Length
                    if ($ricevuti -ne [int64]$a.dimensione) { throw "dimensione ricevuta diversa da quella attesa ($ricevuti invece di $($a.dimensione))" }
                    Move-Item -LiteralPath $tmp -Destination $dest
                    Write-CmLog "Documento copiato: $dest" 'CHANGE'
                } elseif (-not $Applica) { continue }
                Invoke-Mm 'POST' "/api/allegato-ok/$($a.id)" @{ percorso = $dest } | Out-Null
            } catch {
                Write-CmLog "$($Rich.codice) : documento '$($a.nome)' non copiato: $($_.Exception.Message)" 'WARN'
                if ($dest) { Remove-Item -LiteralPath "$dest.tmp" -Force -ErrorAction SilentlyContinue }
            }
        }
    }

    # -----------------------------------------------------------------
    #  VARIANTI (es. S2055Q01): una cartella dentro 10_Com_Var della commessa madre, senza altre cartelle dentro.
    #  Niente verbale proprio: la variante è nel verbale della madre, che prende una nuova revisione (lo fa il Mac mini
    #  e il ramo «già creata» della madre salva il nuovo PDF). Gruppi CMnnnn_Q01_RW e _R.
    #  Solo per madri create da questo script: una madre del vecchio sistema (SharePoint) riapplica i permessi per conto suo
    #  e cancellerebbe quelli della variante.
    # -----------------------------------------------------------------
    function Get-GenteVariante($Richiesta, [System.Collections.Generic.List[string]]$Avvisi) {
        $rw = [System.Collections.Generic.List[string]]::new(); $r = [System.Collections.Generic.List[string]]::new()
        foreach ($x in @($Richiesta.dati.team)) {
            $sam = Get-SamDi $Richiesta $x.p
            if (-not $sam) { $Avvisi.Add("utente $($x.p) non trovato o disabilitato nel dominio"); continue }
            if ($x.a -eq 'RW') { $rw.Add($sam) } else { $r.Add($sam) }
        }
        $rwU = [string[]]@($rw | Sort-Object -Unique)
        $rU  = [string[]]@($r | Where-Object { $_ -notin $rwU } | Sort-Object -Unique)
        return @{ SubRW = $rwU; SubR = $rU }
    }

    function Sync-GruppiVariante([int]$Numero, [string]$Suffisso, [string]$Nome, [hashtable]$Gente) {
        $g = Get-CommessaGroupNames -Numero $Numero -SubCode $Suffisso
        foreach ($k in $g.Keys) { [void](Confirm-CmAdGroup -Name $g[$k] -Description "Variante $Nome ($k)") }
        [string[]]$rwV = @($Gente.SubRW)
        [string[]]$rV  = @($Gente.SubR)
        [void](Sync-CmGroupMembers -GroupName $g['SubRW'] -DesiredSam $rwV)
        [void](Sync-CmGroupMembers -GroupName $g['SubR']  -DesiredSam $rV)
    }

    function Get-VariantiCreate([int]$Numero, [string]$Escludi) {
        # Le varianti già create di una madre, nel formato di Set-CommessaAcl: servono tutte, perché i permessi
        # di 10_Com_Var si ricostruiscono ogni volta dall'elenco completo.
        $madreNome = [string]$stato["S$Numero"].Nome
        $out = [System.Collections.Generic.List[object]]::new()
        foreach ($k in @($stato.Keys)) {
            $v = $stato[$k]
            if ($v -is [System.Collections.IDictionary] -and $v.Tipo -eq 'variante' -and $v.Creata -and [int]$v.Parent -eq $Numero -and $k -ne $Escludi) {
                $out.Add(@{ Code = [string]$v.Code; Path = (Join-Path (Join-Path (Join-Path $cfg.RootPath $madreNome) $cfg.SubcommesseFolder.Name) ([string]$v.Nome)); Closed = $false; CloudEnabled = $false })
            }
        }
        return $out.ToArray()      # chi chiama usa @(...): vuoto resta un elenco vuoto
    }

    function Invoke-Variante($Rich) {
        $codice = [string]$Rich.codice
        $sc = ConvertFrom-SubCodice $codice
        if (-not $sc) {
            Write-CmLog "$codice : codice non riconosciuto come variante" 'WARN'
            Send-Esito $codice 'errore' 'codice non valido: atteso S2055 seguito da lettere ed eventuale numero (es. S2055Q01)'; return
        }
        $numero = [int]$sc.Numero; $suff = [string]$sc.Suffisso
        $codMadre = "S$numero"
        $d = $Rich.dati
        $voce = $stato[$codice]
        $fatta = [bool]($voce -and $voce.Creata)
        $ripresa = [bool]($voce -and $voce.Pending -and -not $voce.Creata)
        $avvisi = [System.Collections.Generic.List[string]]::new()

        # La madre deve essere stata creata da questo script
        $madre = $stato[$codMadre]
        if (-not ($madre -and $madre.Creata)) {
            if (@($richieste | Where-Object { $_.codice -eq $codMadre }).Count) { Write-CmLog "$codice : attendo la creazione della madre $codMadre."; return }
            $t = "la commessa madre $codMadre non è stata creata dal nuovo sistema: la variante va aperta con la procedura attuale"
            Write-CmLog "$codice : non creata: $t" 'WARN'; Send-Esito $codice 'errore' $t; return
        }
        $percMadre = Join-Path $cfg.RootPath ([string]$madre.Nome)
        if (-not (Test-Path -LiteralPath $percMadre)) { Write-CmLog "$codice : cartella della madre non trovata: $percMadre" 'WARN'; return }
        $subRoot = Join-Path $percMadre $cfg.SubcommesseFolder.Name

        if (-not $fatta) {
            # ---------- controlli ----------
            $maxO = if ($cfg.MaxOrdineLength) { [int]$cfg.MaxOrdineLength } else { 40 }
            $cliente = ConvertTo-SafeName ([string]$d.cliente) $cfg.MaxClienteLength
            $ordine  = ConvertTo-SafeName ([string]$d.ordine) $maxO
            $gente   = Get-GenteVariante $Rich $avvisi
            $etichetta = "$numero$suff"
            $problemi = @()
            if (-not $cliente) { $problemi += 'manca il cliente' }
            if (-not $ripresa) {
                if ((Test-Path -LiteralPath $subRoot) -and @(Get-ChildItem -LiteralPath $subRoot -Directory | Where-Object { $_.Name -match "^S?$etichetta(\s|$)" }).Count) { $problemi += "esiste già una cartella $etichetta in $($cfg.SubcommesseFolder.Name)" }
                if (@(Get-ADGroup -Filter "SamAccountName -like '$($cfg.GroupPrefix)${numero}_${suff}_*'" @adp).Count) { $problemi += "esistono già gruppi $($cfg.GroupPrefix)${numero}_${suff}_*" }
            }
            if ($problemi) { Write-CmLog "$codice : non creata: $($problemi -join '; ')" 'WARN'; Send-Esito $codice 'errore' ($problemi -join '; '); return }

            $nome = if ($ripresa) { [string]$voce.Pending } else { "$etichetta $cliente $ordine".Trim() }
            if ([string]::IsNullOrWhiteSpace($nome) -or $nome -notmatch "^$etichetta") { throw "nome cartella variante non valido: '$nome'" }
            $percorso = Join-Path $subRoot $nome
            $base = [IO.Path]::GetFullPath($subRoot).TrimEnd('\') + '\'
            if (-not [IO.Path]::GetFullPath($percorso).StartsWith($base, [StringComparison]::OrdinalIgnoreCase)) { throw "percorso fuori da $($cfg.SubcommesseFolder.Name): $percorso" }

            if (-not $Applica) { Write-CmLog "[simulazione] $codice : creerei '$percorso' (vuota), gruppi $($cfg.GroupPrefix)${numero}_${suff}_RW/_R, permessi su $($cfg.SubcommesseFolder.Name)."; return }

            # ---------- creazione ----------
            if (-not $ripresa) { $stato[$codice] = @{ Pending = $nome; Tipo = 'variante'; Parent = $numero; Code = $suff }; Save-MmState $stato }
            if (-not (Test-Path -LiteralPath $subRoot)) { New-Item -ItemType Directory -Path $subRoot | Out-Null }
            if (-not (Test-Path -LiteralPath $percorso)) { New-Item -ItemType Directory -Path $percorso | Out-Null }   # nessuna sottocartella
            Sync-GruppiVariante $numero $suff $nome $gente
            Send-EsitoTeam $Rich
            $subs = @(Get-VariantiCreate $numero $codice) + @(@{ Code = $suff; Path = $percorso; Closed = $false; CloudEnabled = $false })
            Set-CommessaAcl -Path $percMadre -Numero $numero -Closed $false -CloudEnabled $false -Subs $subs
            $stato[$codice] = @{ Creata = $true; Tipo = 'variante'; Parent = $numero; Code = $suff; Nome = $nome; TeamRev = [int]$Rich.team_rev }
            Save-MmState $stato
            Write-CmLog "Variante creata: $codMadre / $nome" 'CHANGE'
            if ($avvisi.Count) { Write-CmLog "$codice : $($avvisi -join '; ')" 'WARN' }
            Send-Esito $codice 'creata' ("Creata: $percorso" + $(if ($avvisi.Count) { ' · avvisi: ' + ($avvisi -join '; ') } else { '' }))
            Copia-Allegati $Rich $percMadre "$codice - "
            return
        }

        # ---------- variante già creata: solo il team ----------
        if ([int]$Rich.team_rev -ne [int]$voce.TeamRev) {
            $gente = Get-GenteVariante $Rich $avvisi
            if ($Applica) {
                Sync-GruppiVariante $numero ([string]$voce.Code) ([string]$voce.Nome) $gente
                Send-EsitoTeam $Rich
                $voce.TeamRev = [int]$Rich.team_rev; $stato[$codice] = $voce; Save-MmState $stato
                Write-CmLog "$codice : team aggiornato (rev $($Rich.team_rev))" 'CHANGE'
                if ($avvisi.Count) { Write-CmLog "$codice : $($avvisi -join '; ')" 'WARN' }
            } else { Write-CmLog "[simulazione] $codice : aggiornerei il team (rev $($Rich.team_rev))." }
        }
        Copia-Allegati $Rich $percMadre "$codice - "
        Send-Esito $codice 'creata' ("Creata: " + (Join-Path $subRoot ([string]$voce.Nome)))
    }

    # -----------------------------------------------------------------
    #  COPIA SU SHAREPOINT PER I COLLEGHI ESTERNI (cartelle scelte dal capo commessa)
    # -----------------------------------------------------------------
    $script:spConnesso = $false
    function Send-EsitoCloud([string]$Codice, [string]$Testo, [string]$Link = '') {
        $s = $stato[$Codice]
        if ($s -and $s.UltimoEsitoCloud -eq $Testo) { return }
        if (-not $Applica) { Write-CmLog "[simulazione] esito cloud $Codice : $Testo"; return }
        try { Invoke-Mm 'POST' "/api/esito-cloud/$Codice" @{ testo = $Testo; link = $Link } | Out-Null } catch { Write-CmLog "Esito cloud di $Codice non inviato: $($_.Exception.Message)" 'WARN'; return }
        if ($s) { $s.UltimoEsitoCloud = $Testo; Save-MmState $stato }
    }

    function Sync-CloudCommessa($Rich, $Voce, [string]$Percorso, [string]$Nome) {
        <# Cartelle scelte -> SharePoint in sola lettura; Da_Cantiere -> si carica da fuori e rientra sul server (mai sovrascrive).
           Persone: solo le e-mail indicate dal capo (interni o ospiti), più il capo. Il gruppo IT ha sempre il pieno controllo. #>
        $d = $Rich.dati; $codice = [string]$Rich.codice
        if (-not $cfg.ContainsKey('Rclone') -or -not $cfg.Rclone.Exe) { return }                 # cloud non configurato: non fa nulla
        $dc = $cfg.DaCantiereName
        $esistenti = @(Get-ChildItem -LiteralPath $Percorso -Directory | Select-Object -ExpandProperty Name)
        $wanted = @(@($d.cloud) | Where-Object { $_ -and $_ -in $esistenti -and $_ -ne $dc })
        $persone = @(@($d.cloud_persone) | Where-Object { $_.email })
        $attivo = [bool]($Voce.CloudAttivo)
        $oggi = Get-Date

        if ($wanted.Count -eq 0 -or $persone.Count -eq 0) {
            if (-not $attivo) { return }
            if (-not $Applica) { Write-CmLog "[simulazione] $codice : toglierei la copia da SharePoint (ultimo rientro di Da_Cantiere)."; return }
            if (-not $script:spConnesso) { Connect-CmSharePoint; $script:spConnesso = $true }
            foreach ($f in @($Voce.CloudCartelle)) {
                try { Sync-CloudInbound -RelPath "$Nome/$f/$dc" -LocalPath (Join-Path (Join-Path $Percorso $f) $dc) } catch { Write-CmLog "Rientro finale $Nome/$f : $($_.Exception.Message)" 'WARN' }
            }
            Remove-CloudFolder $Nome
            $Voce.CloudAttivo = $false; $Voce.CloudCartelle = @(); $Voce.CloudRev = [int]$Rich.cloud_rev; $stato[$codice] = $Voce; Save-MmState $stato
            Write-CmLog "$codice : copia SharePoint rimossa" 'CHANGE'
            Send-EsitoCloud $codice 'Condivisione spenta, copia tolta da SharePoint.'
            return
        }

        # limite di dimensione (come nel vecchio sistema)
        $maxGB = if ($cfg.ContainsKey('Cloud') -and $cfg.Cloud.MaxGB) { [double]$cfg.Cloud.MaxGB } else { 0 }
        $numeroC = [int]$Voce.Numero
        $eccezione = $cfg.ContainsKey('Cloud') -and $cfg.Cloud.Eccezioni -and ($numeroC -in @($cfg.Cloud.Eccezioni))
        if ($maxGB -gt 0 -and -not $eccezione) {
            $chiaveDim = ($wanted -join ',')
            $vecchio = (-not $Voce.CloudDimAt) -or (($oggi - [datetime]$Voce.CloudDimAt).TotalHours -ge 24)
            if ($Voce.CloudDimChiave -ne $chiaveDim -or $vecchio) {
                $bytes = 0L
                foreach ($f in $wanted) { $bytes += [long]((Get-ChildItem -LiteralPath (Join-Path $Percorso $f) -Recurse -File -Force -ErrorAction SilentlyContinue | Where-Object { $_.Name -ne 'Thumbs.db' } | Measure-Object Length -Sum).Sum) }
                $Voce.CloudDimChiave = $chiaveDim; $Voce.CloudDimGB = [math]::Round($bytes / 1GB, 2); $Voce.CloudDimAt = $oggi.ToString('o')
            }
            if ([double]$Voce.CloudDimGB -gt $maxGB) {
                Write-CmLog "$codice : cartelle per SharePoint $($Voce.CloudDimGB) GB, oltre il limite di $maxGB GB: copia non eseguita" 'WARN'
                Send-EsitoCloud $codice "Copia sospesa: le cartelle scelte pesano $($Voce.CloudDimGB) GB, oltre il limite di $maxGB GB. Riduci la scelta o chiedi all'IT."
                return
            }
        }

        if (-not $Applica) { Write-CmLog "[simulazione] $codice : copierei su SharePoint ($($wanted -join ', ')) per $($persone.Count) persone; Da_Cantiere in carica."; return }
        if (-not $script:spConnesso) { Connect-CmSharePoint; $script:spConnesso = $true }

        $cambiato = [int]$Rich.cloud_rev -ne [int]$Voce.CloudRev -or -not $attivo
        $capoMail = $null
        $samCapo = Get-SamDi $Rich $d.capo
        if ($samCapo) { $capoMail = [string](Get-ADUser -Filter "SamAccountName -eq '$($samCapo -replace "'", "''")'" -Properties mail @adp).mail }

        Confirm-CloudFolder $Nome
        if ($cambiato) { Set-CloudFolderPermissions -RelPath $Nome -Grants @() }
        foreach ($f in $wanted) {
            $rel = "$Nome/$f"
            Confirm-CloudFolder $rel
            Confirm-CloudFolder "$rel/$dc"
            $dcLocale = Join-Path (Join-Path $Percorso $f) $dc
            if (-not (Test-Path -LiteralPath $dcLocale)) { New-Item -ItemType Directory -Path $dcLocale | Out-Null }
            if ($cambiato) {
                $g = @($persone | ForEach-Object { [pscustomobject]@{ Group = $null; User = $_.email; Role = 'Read' } })
                if ($capoMail) { $g += [pscustomobject]@{ Group = $null; User = $capoMail; Role = 'Read' } }
                Set-CloudFolderPermissions -RelPath $rel -Grants $g
                # la sottocartella Da_Cantiere di ogni cartella condivisa: qui si può caricare
                $g = @($persone | ForEach-Object { [pscustomobject]@{ Group = $null; User = $_.email; Role = $(if ($_.carica) { 'Contribute' } else { 'Read' }) } })
                if ($capoMail) { $g += [pscustomobject]@{ Group = $null; User = $capoMail; Role = 'Contribute' } }
                Set-CloudFolderPermissions -RelPath "$rel/$dc" -Grants $g
            }
        }

        # Cartelle non più scelte: ultimo rientro dei file caricati, poi via dal cloud. (Anche la vecchia Da_Cantiere alla radice.)
        if ($cambiato) {
            foreach ($n in Get-CloudSubfolderNames $Nome) {
                if ($n -notin $wanted) {
                    if ($n -in @($Voce.CloudCartelle)) { try { Sync-CloudInbound -RelPath "$Nome/$n/$dc" -LocalPath (Join-Path (Join-Path $Percorso $n) $dc) } catch { } }
                    Remove-CloudFolder "$Nome/$n"
                }
            }
        }

        # Copia dei file: al massimo ogni CloudMinuti (predefinito 30), o subito se è cambiata la scelta
        $ogni = if ($mm.ContainsKey('CloudMinuti')) { [int]$mm.CloudMinuti } else { 30 }
        $scaduto = (-not $Voce.CloudUltimo) -or (($oggi - [datetime]$Voce.CloudUltimo).TotalMinutes -ge $ogni)
        if ($cambiato -or $scaduto) {
            foreach ($f in $wanted) { Sync-CloudOutbound -LocalPath (Join-Path $Percorso $f) -RelPath "$Nome/$f" }
            $Voce.CloudUltimo = $oggi.ToString('o')
        }
        foreach ($f in $wanted) { Sync-CloudInbound -RelPath "$Nome/$f/$dc" -LocalPath (Join-Path (Join-Path $Percorso $f) $dc) }   # rientro dei file caricati da fuori: a ogni giro
        $Voce.CloudAttivo = $true; $Voce.CloudCartelle = @($wanted); $Voce.CloudRev = [int]$Rich.cloud_rev; $stato[$codice] = $Voce; Save-MmState $stato
        if ($cambiato) { Write-CmLog "$codice : SharePoint allineato ($($wanted -join ', '); $($persone.Count) persone)" 'CHANGE' }
        $sp = $cfg.SharePoint
        $link = ('{0}/{1}/{2}' -f ([string]$sp.SiteUrl).TrimEnd('/'), ([string]$sp.CloudLibraryUrl).Trim('/'), [uri]::EscapeDataString($Nome))
        Send-EsitoCloud $codice ("Copia su SharePoint attiva: " + ($wanted -join ', ') + " · " + $oggi.ToString('dd/MM HH:mm')) $link
    }

    # -----------------------------------------------------------------
    #  ADOZIONE di una commessa aperta col vecchio sistema: non crea, non cambia permessi, non tocca i file.
    #  Trova la cartella e i gruppi che esistono già e dice al Mac mini qual è l'ultima revisione del verbale.
    # -----------------------------------------------------------------
    function Invoke-Adozione($Rich, [int]$Numero) {
        $codice = [string]$Rich.codice
        $trovate = @(Find-CommessaFolder $Numero)
        if ($trovate.Count -ne 1) { Send-Esito $codice 'errore' "Adozione: trovate $($trovate.Count) cartelle per il numero $Numero (ne serve una)."; Write-CmLog "$codice : adozione non possibile, cartelle trovate: $($trovate.Count)" 'WARN'; return }
        $g = Get-CommessaGroupNames -Numero $Numero
        $mancano = @($g.Keys | Where-Object { -not (Get-ADGroup -Filter "SamAccountName -eq '$($g[$_])'" @adp) })
        if ($mancano.Count -eq $g.Count) { Send-Esito $codice 'errore' "Adozione: nel dominio non ci sono i gruppi $($cfg.GroupPrefix)${Numero}_*."; Write-CmLog "$codice : adozione non possibile, gruppi assenti" 'WARN'; return }
        $cartella = $trovate[0]
        $amm = Join-Path $cartella.FullName '01_Amm'
        $revBase = -1
        if (Test-Path -LiteralPath $amm) {
            foreach ($f in Get-ChildItem -LiteralPath $amm -File -Filter "Verbale apertura commessa $Numero Rev *.pdf") {
                if ($f.Name -match "Rev (\d+)\.pdf$") { $revBase = [math]::Max($revBase, [int]$Matches[1]) }
            }
        }
        if (-not $Applica) { Write-CmLog "[simulazione] $codice : adotterei '$($cartella.FullName)' (gruppi trovati, ultima revisione del verbale: $revBase)."; return }
        $stato[$codice] = @{ Creata = $true; Adottata = $true; Nome = $cartella.Name; Numero = $Numero; TeamRev = [int]$Rich.team_rev; Rev = $revBase; TeamAck = [int]$Rich.team_rev }
        Save-MmState $stato
        try { Invoke-Mm 'POST' "/api/esito-adozione/$codice" @{ nome = $cartella.FullName; rev_base = $revBase } | Out-Null }
        catch { $stato.Remove($codice); Save-MmState $stato; throw }
        Write-CmLog "$codice : adottata ($($cartella.Name)); ultima revisione del verbale: $revBase" 'CHANGE'
    }

    # -----------------------------------------------------------------
    #  ELABORAZIONE
    # -----------------------------------------------------------------
    $errori = [System.Collections.Generic.List[string]]::new()
    # Prima le commesse, poi le varianti (una variante aspetta la sua madre)
    $richieste = @($richieste | Sort-Object @{ Expression = { $_.codice -notmatch '^S\d{4,5}$' } }, codice)
    foreach ($rich in $richieste) {
        $codice = [string]$rich.codice
        try {
            if ($codice -notmatch '^S\d{4,5}$') { Invoke-Variante $rich; continue }
            $numero = ConvertFrom-Codice $codice
            $d = $rich.dati
            $voce = $stato[$codice]
            $fatta = [bool]($voce -and $voce.Creata)
            $ripresa = [bool]($voce -and $voce.Pending -and -not $voce.Creata)
            $avvisi = [System.Collections.Generic.List[string]]::new()

            if (-not $fatta -and $d.adotta) { Invoke-Adozione $rich $numero; continue }
            if (-not $fatta) {
                # ---------- controlli ----------
                $cliente = ConvertTo-SafeName ([string]$d.cliente) $cfg.MaxClienteLength
                $descr   = ConvertTo-SafeName ([string]$d.breve) $cfg.MaxDescrizioneLength
                $gente   = Get-Gente $rich $avvisi
                $problemi = @()
                if (-not $numero)  { $problemi += "codice non valido ($codice)" }
                if (-not $cliente) { $problemi += 'manca il cliente' }
                if (-not $descr)   { $problemi += 'manca la descrizione breve' }
                if (-not $gente.Capo) { $problemi += "capo commessa non trovato nel dominio ($($d.capo))" }
                elseif (-not (Get-RoleMemberSet 'CapiCommessa').Contains($gente.Capo)) { $problemi += "$($d.capo) non è nel gruppo Capi commessa" }
                if ($numero -and -not $ripresa) {
                    if ((Find-CommessaFolder $numero).Count) { $problemi += "esiste già una cartella per il numero $numero sul server" }
                    $gruppi = @(Get-ADGroup -Filter "SamAccountName -like '$($cfg.GroupPrefix)${numero}_*'" @adp)
                    if ($gruppi.Count) { $problemi += "esistono già gruppi $($cfg.GroupPrefix)${numero}_*: commessa del vecchio sistema" }
                }
                if ($problemi) { Write-CmLog "$codice : non creata: $($problemi -join '; ')" 'WARN'; Send-Esito $codice 'errore' ($problemi -join '; '); continue }

                $nome = if ($ripresa) { [string]$voce.Pending } else { "$numero $cliente $descr" }
                if ([string]::IsNullOrWhiteSpace($nome) -or $nome -notmatch '^\d{4,5} ') { throw "nome cartella non valido: '$nome'" }
                $percorso = Join-Path $cfg.RootPath $nome
                $radice = [IO.Path]::GetFullPath($cfg.RootPath).TrimEnd('\') + '\'
                if (-not [IO.Path]::GetFullPath($percorso).StartsWith($radice, [StringComparison]::OrdinalIgnoreCase) -or
                    [IO.Path]::GetFullPath($percorso).TrimEnd('\') -eq $radice.TrimEnd('\')) { throw "percorso fuori dalla cartella principale: $percorso" }

                if (-not $Applica) {
                    Write-CmLog "[simulazione] $codice : creerei '$percorso', gruppi $($cfg.GroupPrefix)${numero}_*, permessi, verbale Rev $($rich.rev)."; continue
                }

                # ---------- creazione ----------
                if (-not $ripresa) { $stato[$codice] = @{ Pending = $nome; Numero = $numero }; Save-MmState $stato }
                New-CommessaFolders -Path $percorso -Resume:$ripresa
                Sync-Gruppi $numero $nome $gente
                Send-EsitoTeam $rich
                Set-CommessaAcl -Path $percorso -Numero $numero -Closed $false -CloudEnabled $false
                $verbale = Save-Verbale $codice $percorso $numero ([int]$rich.rev)
                if (-not $verbale) { $avvisi.Add('verbale non salvato') }
                $stato[$codice] = @{ Creata = $true; Nome = $nome; Numero = $numero; TeamRev = [int]$rich.team_rev; Rev = [int]$rich.rev }
                Save-MmState $stato
                Copia-Allegati $rich $percorso
                Write-CmLog "Commessa creata: $nome" 'CHANGE'
                Send-Esito $codice 'creata' ("Creata: $((Join-Path $cfg.RootPath $nome))" + $(if ($avvisi.Count) { ' · avvisi: ' + ($avvisi -join '; ') } else { '' }))
                continue
            }

            # ---------- commessa già creata: team e verbale ----------
            $percorso = Join-Path $cfg.RootPath ([string]$voce.Nome)
            if (-not (Test-Path -LiteralPath $percorso)) { Write-CmLog "$codice : cartella non trovata: $percorso" 'WARN'; continue }
            if ([int]$rich.team_rev -ne [int]$voce.TeamRev) {
                $gente = Get-Gente $rich $avvisi
                if (-not $gente.Capo) { Write-CmLog "$codice : capo non trovato, team non aggiornato" 'WARN' }
                elseif ($Applica) {
                    Sync-Gruppi $numero ([string]$voce.Nome) $gente
                    Send-EsitoTeam $rich
                    $voce.TeamRev = [int]$rich.team_rev; $stato[$codice] = $voce; Save-MmState $stato
                    Write-CmLog "$codice : team aggiornato (rev $($rich.team_rev))" 'CHANGE'
                    if ($avvisi.Count) { Write-CmLog "$codice : $($avvisi -join '; ')" 'WARN' }
                } else { Write-CmLog "[simulazione] $codice : aggiornerei il team (rev $($rich.team_rev))." }
            }
            if ([int]$rich.rev -gt [int]$voce.Rev) {
                if ($Applica) {
                    if (Save-Verbale $codice $percorso $numero ([int]$rich.rev)) { $voce.Rev = [int]$rich.rev; $stato[$codice] = $voce; Save-MmState $stato }
                } else { Write-CmLog "[simulazione] $codice : salverei il verbale Rev $($rich.rev)." }
            }
            if ($Applica -and [int]$voce.TeamAck -ne [int]$rich.team_rev) { Send-EsitoTeam $rich; $voce.TeamAck = [int]$rich.team_rev; $stato[$codice] = $voce; Save-MmState $stato }
            Copia-Allegati $rich $percorso
            try { Sync-CloudCommessa $rich $voce $percorso ([string]$voce.Nome) } catch { Write-CmLog "$codice : cloud: $($_.Exception.Message)" 'WARN'; Send-EsitoCloud $codice ("Errore nella copia su SharePoint: " + $_.Exception.Message) }
            Send-Esito $codice 'creata' ("Creata: $((Join-Path $cfg.RootPath ([string]$voce.Nome)))")
        } catch {
            $msg = "Commessa $codice : $($_.Exception.Message)"
            Write-CmLog $msg 'ERROR'; $errori.Add($msg)
            try { Send-Esito $codice 'errore' ("Errore, l'IT è stato avvisato: " + $_.Exception.Message) } catch { }
        }
    }

    if ($errori.Count) { Write-CmLog "=== Fine con $($errori.Count) errori ===" 'ERROR'; exit 1 }
    Write-CmLog '=== Fine ==='
}
catch {
    try { Write-CmLog "ERRORE: $($_.Exception.Message)" 'ERROR' } catch { Write-Host "ERRORE: $($_.Exception.Message)" }
    exit 1
}
finally {
    $mutex.ReleaseMutex()
}
