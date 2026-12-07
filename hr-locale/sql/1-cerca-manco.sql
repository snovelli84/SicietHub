/* SOLA LETTURA: dove e' scritto MANCO in SICIET_M4. Eseguire in SSMS come amministratore. */
USE [SICIET_M4];
SET NOCOUNT ON;
DECLARE @t sysname, @c sysname, @sql nvarchar(max);
CREATE TABLE #trovati (tabella sysname, colonna sysname, righe int);
DECLARE cur CURSOR LOCAL FAST_FORWARD FOR
    SELECT t.name, c.name FROM sys.tables t JOIN sys.columns c ON c.object_id = t.object_id
    WHERE TYPE_NAME(c.system_type_id) IN ('char','nchar','varchar','nvarchar') AND (c.max_length >= 5 OR c.max_length = -1);
OPEN cur; FETCH NEXT FROM cur INTO @t, @c;
WHILE @@FETCH_STATUS = 0
BEGIN
    SET @sql = N'INSERT #trovati SELECT N''' + @t + N''', N''' + @c + N''', COUNT(*) FROM dbo.' + QUOTENAME(@t)
             + N' WITH (NOLOCK) WHERE ' + QUOTENAME(@c) + N' LIKE N''%MANCO MARIO%'' OR ' + QUOTENAME(@c)
             + N' LIKE N''%MARIO MANCO%'' OR ' + QUOTENAME(@c) + N' = N''MANCO'' HAVING COUNT(*) > 0;';
    EXEC (@sql);
    FETCH NEXT FROM cur INTO @t, @c;
END
CLOSE cur; DEALLOCATE cur;
SELECT * FROM #trovati ORDER BY tabella, colonna;
DROP TABLE #trovati;
/* chi crea le righe dei rapportini di questa persona (utente 224) */
SELECT WorkerID, Name, LastName FROM dbo.RM_Workers WHERE WorkerID = 224;
