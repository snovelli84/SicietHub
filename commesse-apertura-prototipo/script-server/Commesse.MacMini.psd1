@{
    # Indirizzo del servizio Apertura commesse sul Mac mini (porta riservata allo script, vedi permessi.json -> ip_script_apertura)
    BaseUrl            = 'https://hub.siciet.it:8448'

    # File con la sola chiave (una riga), leggibile solo dall'utenza che esegue l'attività pianificata.
    # Stessa chiave del Portachiavi del Mac mini: voce "siciet-apertura-chiave".
    KeyFile            = 'C:\Commesse\segreti\apertura-chiave.txt'

    TimeoutSec         = 30
    MaxRichiesteAlGiro = 10

    # Struttura delle cartelle delle commesse NUOVE (sostituisce "Folders" della configurazione principale
    # solo per questo script: le commesse del vecchio sistema restano con la struttura attuale).
    # Sintassi come in Commesse.config.psd1: Chi:Livello, Team:* = livello scelto dal capo, Eco:* = team con accesso economico.
    Cartelle = @(
        @{ Name = '01_Amm';       Access = @('Direzione:RW', 'Amministrazione:RW', 'Capo:RW') }
        @{ Name = '02_Gest_Comm'; Access = @('Direzione:RW', 'Amministrazione:RW', 'Capo:RW', 'Eco:*') }
        @{ Name = '03_Ing';       Access = @('Direzione:RW', 'Capo:RW', 'Team:*') }
        @{ Name = '04_Forn';      Access = @('Direzione:RW', 'Amministrazione:RW', 'Acquisti:RW', 'Capo:RW', 'Eco:*') }
        @{ Name = '05_Qual';      Access = @('Direzione:RW', 'Capo:RW', 'Team:*', 'Qualita:RW') }
        @{ Name = '06_Sicur';     Access = @('Direzione:RW', 'Capo:RW', 'Team:*', 'Sicurezza:RW') }
        @{ Name = '07_Cert_Coll'; Access = @('Direzione:RW', 'Capo:RW', 'Team:*', 'Qualita:RW', 'Certificazioni:RW') }
        @{ Name = '08_Foto';      Access = @('Direzione:RW', 'Capo:RW', 'Team:*') }
        @{ Name = '09_Doc_Fin';   Access = @('Direzione:RW', 'Amministrazione:R', 'Capo:RW', 'Team:*') }
    )
}
