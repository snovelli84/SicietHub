-- SOLA STRUTTURA (nessun dato): tabelle e colonne di Quartaevo legate a fornitori, qualifiche e documenti.
-- Da eseguire in SSMS sul database Q3 con un utente amministratore. Copia il risultato e mandamelo.
USE Q3;
-- 1) Tabelle dei fornitori / qualifiche / documenti, con numero di righe
SELECT t.name AS tabella, SUM(p.rows) AS righe
FROM sys.tables t JOIN sys.partitions p ON p.object_id=t.object_id AND p.index_id IN (0,1)
WHERE t.name LIKE 'MYQBT[_]SUP%' OR t.name LIKE 'MYQBT[_]%DOC%' OR t.name LIKE 'MYQBT[_]%QLF%' OR t.name LIKE 'MYQBT[_]%CNT%'
GROUP BY t.name ORDER BY t.name;
-- 2) Colonne di quelle tabelle (nome e tipo)
SELECT t.name AS tabella, c.name AS colonna, ty.name AS tipo
FROM sys.tables t JOIN sys.columns c ON c.object_id=t.object_id JOIN sys.types ty ON ty.user_type_id=c.user_type_id
WHERE t.name LIKE 'MYQBT[_]SUP%' OR t.name LIKE 'MYQBT[_]%QLF%'
ORDER BY t.name, c.column_id;
