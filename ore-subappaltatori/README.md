# SICIET Ore subappaltatori (porta 8092, solo 127.0.0.1)
Ore dei dipendenti dei subappaltatori per commessa e variante: da qui nasce l'ordine (ore × tariffa), poi la fattura.
Flusso: il capo compila (o importa il file Excel mensile, foglio RIEP) -> «Conferma» blocca il mese e prepara una mail per subappaltatore
all'ufficio acquisti (config/predefinite.json: acquisti, invio_mail=false = solo prova a destinatari_prova) -> Pagamenti legge /api/pagamenti?piva=.
Dati: data/ore.db (SQLite). Per aggiungere commesse: config «commesse». Non ancora registrato nell'HUB (accessi per persona da fare).
