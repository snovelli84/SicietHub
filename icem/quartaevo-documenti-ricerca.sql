-- SOLA STRUTTURA (nessun dato). Serve a capire dove Quartaevo tiene i testi delle domande/requisiti e i file dei documenti.
-- Eseguire in SSMS su Q3 come amministratore e mandare i risultati.
USE Q3;
-- 1) tabelle dei requisiti/domande/argomenti (testi: «DURC», «DVR»...)
SELECT t.name AS tabella, SUM(p.rows) AS righe
FROM sys.tables t JOIN sys.partitions p ON p.object_id=t.object_id AND p.index_id IN (0,1)
WHERE t.name LIKE '%QUEST%' OR t.name LIKE '%QUESTN%' OR t.name LIKE '%ARGMNT%' OR t.name LIKE '%REQUIS%' OR t.name LIKE '%MESSTR%' OR t.name LIKE '%METRIC%'
GROUP BY t.name ORDER BY t.name;
-- 2) tabelle con colonne di file (varbinary/image) e relative dimensioni: li' stanno i documenti caricati
SELECT t.name AS tabella, c.name AS colonna, ty.name AS tipo, (SELECT SUM(p.rows) FROM sys.partitions p WHERE p.object_id=t.object_id AND p.index_id IN (0,1)) AS righe
FROM sys.tables t JOIN sys.columns c ON c.object_id=t.object_id JOIN sys.types ty ON ty.user_type_id=c.user_type_id
WHERE ty.name IN ('varbinary','image') ORDER BY t.name;
-- 3) colonne delle tabelle 'DOC' (se diverse dalle precedenti)
SELECT t.name AS tabella, c.name AS colonna, ty.name AS tipo
FROM sys.tables t JOIN sys.columns c ON c.object_id=t.object_id JOIN sys.types ty ON ty.user_type_id=c.user_type_id
WHERE t.name IN ('MYQBT_DOCCFG','MYQBT_DOCCFGDET_DOC') ORDER BY t.name, c.column_id;
