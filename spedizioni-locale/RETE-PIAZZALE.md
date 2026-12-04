# Spedizioni nel capannone del piazzale: cosa serve dalla rete

## Situazione
Tablet e telefoni devono usare l'app «Spedizioni» dal capannone/tendone nel piazzale, dove il Wi-Fi aziendale
non arriva. Lì si fanno entrata merce, controllo qualità e, più avanti, il carico dei container.

- Server: Mac mini `10.10.60.14`, porta `8086` (HTTP), solo rete interna.
- L'app **non ha password**: non va esposta su internet (niente port forwarding, niente tunnel pubblici).

## Soluzione da valutare: portare il Wi-Fi nel capannone
(La VPN è stata esclusa il 04/12/2026.)

- Ponte radio dall'edificio al piazzale più un access point da esterno nel capannone.
- Serve la corrente nel capannone e un punto di fissaggio in vista dell'edificio.
- Sulla stessa rete interna: i dispositivi devono raggiungere `10.10.60.14` porta `8086`.
- Nessuna SIM e niente da configurare sui tablet, a parte il Wi-Fi.

## Domande per chi gestisce la rete
- Si può fare? Con quali apparati, che costo e in quanto tempo?
- Quanto dista il capannone dall'edificio, e c'è visuale libera?

## Intanto: modalità senza rete (già attiva nell'app)
1. In ufficio, con il Wi-Fi: aprire l'app, scrivere il nome in «Chi sei», toccare **Prepara per andare senza rete**
   e aspettare la spunta ✓.
2. Andare nel capannone **senza chiudere né ricaricare la pagina**.
3. Registrare normalmente: le voci restano segnate «da inviare».
4. Tornati in zona Wi-Fi, tenere la pagina aperta finché il riquadro in alto sparisce.

Se il telefono chiude la pagina da solo (succede dopo lunghe pause), le registrazioni in coda restano salvate
e partono alla riapertura con il Wi-Fi, ma nel capannone l'app non si riapre.
Per annullare una registrazione già inviata serve la rete.
