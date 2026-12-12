-- PASSO 2 (da eseguire in SSMS su Q3, come amministratore): capire il legame persona -> documenti. SOLO LETTURA, nessuna modifica.

-- A) colonne delle tabelle dei puntatori e dei documenti personali
SELECT TABLE_NAME, ORDINAL_POSITION, COLUMN_NAME, DATA_TYPE
FROM INFORMATION_SCHEMA.COLUMNS
WHERE TABLE_NAME IN ('INT_PUNTATORI_DOC','MYQBT_EMPLYEDET_DOC','MYQBT_EMPVARDET_DOC')
ORDER BY TABLE_NAME, ORDINAL_POSITION;

-- B) un esempio: i documenti collegati a Biagini (scheda anagrafica, documenti personali, attestati dei corsi)
SELECT e.COD_CICLO, e.COD_RIFERIMENTO, e.TXT_SURNAME, e.TXT_NAME, e.KEY_HR, e.UID_INSTANCE, e.DOC_CURRICULUM
FROM dbo.MYQBT_EMPLYE e WHERE e.TXT_SURNAME LIKE 'Biagini%';

SELECT TOP 50 d.* FROM dbo.MYQBT_EMPLYEDET_DOC d
JOIN dbo.MYQBT_EMPLYE e ON e.COD_AZIENDA=d.COD_AZIENDA AND e.COD_CICLO=d.COD_CICLO AND e.REV_CICLO=d.REV_CICLO
WHERE e.TXT_SURNAME LIKE 'Biagini%';

SELECT TOP 5 * FROM dbo.INT_PUNTATORI_DOC;

-- C) l'elenco dei tipi di documento (per escludere quelli sanitari): codici usati e quante volte
SELECT UID_DOC_TYPE, COUNT(*) n, MIN(TXT_DOC_NUMBER) esempio FROM dbo.MYQBT_EMPLYEDET_DOC GROUP BY UID_DOC_TYPE ORDER BY n DESC;
