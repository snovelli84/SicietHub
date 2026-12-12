-- SOLA STRUTTURA (nessun dato di persone, nessun file). Serve a capire dove Quartaevo collega i documenti ai dipendenti
-- (attestati dei corsi, abilitazioni, contratti, ecc.) e come distinguere i documenti sanitari, che restano ESCLUSI.
-- Eseguire in SSMS su Q3 come amministratore e mandare i risultati (anche copiati come testo).
USE Q3;

-- 1) colonne NON binarie della tabella dei file e dimensioni complessive
SELECT c.column_id, c.name AS colonna, ty.name AS tipo, c.max_length
FROM sys.columns c JOIN sys.types ty ON ty.user_type_id = c.user_type_id
WHERE c.object_id = OBJECT_ID('dbo.QPRT_DOCUMENTI2') ORDER BY c.column_id;
SELECT COUNT(*) AS righe, SUM(DATALENGTH(PDF)) / 1048576 AS mb_pdf, SUM(DATALENGTH(OGGETTO)) / 1048576 AS mb_oggetto FROM dbo.QPRT_DOCUMENTI2;

-- 2) in quali tabelle esistono colonne che puntano ai documenti (DOC_DOCUMENTAL, CFG_DOC_DOCUMENT, ecc.)
SELECT t.name AS tabella, c.name AS colonna, ty.name AS tipo,
       (SELECT SUM(p.rows) FROM sys.partitions p WHERE p.object_id = t.object_id AND p.index_id IN (0, 1)) AS righe
FROM sys.tables t JOIN sys.columns c ON c.object_id = t.object_id JOIN sys.types ty ON ty.user_type_id = c.user_type_id
WHERE c.name LIKE '%DOC%' OR c.name LIKE '%ATTACH%' OR c.name LIKE '%FILE%' OR c.name LIKE '%ALLEG%'
ORDER BY t.name, c.column_id;

-- 3) tutte le colonne (solo nomi e tipi) delle tabelle delle persone, dei corsi e delle competenze
SELECT t.name AS tabella, c.column_id, c.name AS colonna, ty.name AS tipo
FROM sys.tables t JOIN sys.columns c ON c.object_id = t.object_id JOIN sys.types ty ON ty.user_type_id = c.user_type_id
WHERE t.name IN ('MYQBT_EMPLYE', 'MYQBT_HRDSSR', 'MYQBT_HRDSSRDET_SKILL', 'MYQBT_TRGCRS', 'MYQBT_TRGCRSDET_ATD', 'MYQBT_HRSKIL')
ORDER BY t.name, c.column_id;

-- 4) altre tabelle il cui nome fa pensare a documenti, certificati, visite, idoneità (solo nomi e numero di righe)
SELECT t.name AS tabella, SUM(p.rows) AS righe
FROM sys.tables t JOIN sys.partitions p ON p.object_id = t.object_id AND p.index_id IN (0, 1)
WHERE t.name LIKE '%DOC%' OR t.name LIKE '%CERT%' OR t.name LIKE '%MEDIC%' OR t.name LIKE '%HEALTH%' OR t.name LIKE '%FIT%' OR t.name LIKE '%IDON%' OR t.name LIKE '%VISIT%' OR t.name LIKE '%TRG%'
GROUP BY t.name ORDER BY t.name;
