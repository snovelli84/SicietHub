/* Quartaevo (SICIET Q3): permessi in SOLA LETTURA per colonna sui FORNITORI, per SICIET Pagamenti.
   Scopo: vedere se un subappaltatore ha qualifica e documenti in regola prima di autorizzare un pagamento.
   Legge solo: anagrafica essenziale (nome, P.IVA, categoria), qualifiche con date, requisiti/documenti con date,
   stato e se c'e' un allegato (numero identificativo, mai il file).
   ESCLUSI di proposito: elenchi del personale dei fornitori (SUPCNTDET_PERS, SUPCCGDET_PERS: nomi, CF, nascita, badge),
   contatti ed e-mail, indirizzi, bilanci, mezzi/attrezzature, note libere e risposte in testo libero, firme.
   Si puo' rieseguire senza danni. Eseguire in SSMS come amministratore. L'utente siciet_dashboard esiste gia'. */
USE [Q3];
GO
/* fornitori: nome, P.IVA, codice fiscale, categoria/classe */
GRANT SELECT ON dbo.MYQBT_SUPLR (COD_AZIENDA, COD_CICLO, REV_CICLO, COD_RIFERIMENTO, STATO_CORRENTE, TEST_, UID_INSTANCE, DES_INSTANCE,
    TXT_VAT, TXT_TAX, KEY_CLASS, KEY_GROUP, KEY_CATEGORY, KEY_SECTOR) TO [siciet_dashboard];
/* requisiti/documenti per fornitore: domanda, scadenza, stato, id allegato */
GRANT SELECT ON dbo.MYQBT_SUPLRDET_REQUIS (COD_AZIENDA, COD_CICLO, REV_CICLO, COD_RIFERIMENTO, POS, TEST_, STATO_CORRENTE,
    KEY_QUESTION, KEY_QUALIFIC_REQ, DT_EXPIRATION_REQ, KEY_OBJECT_REQ, DT_QUALIFIC_REQ, KEY_STATUS_REQ, CFG_DOC_DOCUMENT) TO [siciet_dashboard];
/* qualifiche: a chi si riferiscono, oggetto (QC002...), stato, date di qualifica e scadenza */
GRANT SELECT ON dbo.MYQBT_SUPQLF (COD_AZIENDA, COD_CICLO, REV_CICLO, COD_RIFERIMENTO, STATO_CORRENTE, TEST_, UID_INSTANCE, DES_INSTANCE,
    KEY_REFERENCE_TYPE, KEY_REFERENCE, KEY_OBJECT, KEY_QUAL_STATUS, UID_QUALIFIED, UID_RESULT, DT_QUALIFIED, DT_EXP_QUALIFIED, FLG_WARNING) TO [siciet_dashboard];
/* requisiti di ogni qualifica: argomento, esito, critico, scadenza documento, id allegato (niente note o testi liberi) */
GRANT SELECT ON dbo.MYQBT_SUPQLFDET_REQUIS (COD_AZIENDA, COD_CICLO, REV_CICLO, COD_RIFERIMENTO, POS, TEST_, STATO_CORRENTE,
    KEY_ARGUMENT, DES_ARGUMENT, KEY_QUESTION, FLG_QUE_NOTAPPLICABLE, FLG_NOTAP, FLG_EVALUATE, FLG_CRITICAL, FLG_OK, FLG_NOTOK,
    KEY_QUE_STATUS, DT_DOC_EXP, DOC_DOCUMENTAL) TO [siciet_dashboard];
/* decodifica: oggetti di qualifica, requisiti richiesti da ciascuno, stati di qualifica */
GRANT SELECT ON dbo.MYQBT_QLFOBJ (COD_AZIENDA, COD_CICLO, REV_CICLO, COD_RIFERIMENTO, STATO_CORRENTE, TEST_, UID_INSTANCE, DES_INSTANCE,
    KEY_REFERENCE_TYPE, N_INTERVAL, N_INTERVAL_FREQ) TO [siciet_dashboard];
GRANT SELECT ON dbo.MYQBT_QLFOBJDET_REQUIS (COD_AZIENDA, COD_CICLO, REV_CICLO, COD_RIFERIMENTO, POS, TEST_, STATO_CORRENTE,
    KEY_REQUISITE, KEY_ARGUMENT) TO [siciet_dashboard];
GRANT SELECT ON dbo.MYQBT_QLFSTS (COD_AZIENDA, COD_CICLO, REV_CICLO, COD_RIFERIMENTO, STATO_CORRENTE, TEST_, UID_INSTANCE, DES_INSTANCE) TO [siciet_dashboard];
/* contratti con i fornitori: chi, da quando a quando, categoria (solo 5 righe, da valutare) */
GRANT SELECT ON dbo.MYQBT_SUPCNT (COD_AZIENDA, COD_CICLO, REV_CICLO, COD_RIFERIMENTO, STATO_CORRENTE, TEST_, UID_INSTANCE, DES_INSTANCE,
    KEY_REFERENCE_TYPE, KEY_REFERENCE, KEY_CATEGORY, DT_START_VALIDITY, DT_END_VALIDITY) TO [siciet_dashboard];
GO
