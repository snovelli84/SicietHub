/* Quartaevo: trova in quali tabelle sono descritti i codici (EMPCNT1, CTRDRT0002, EMPCLS0001, EMPQUL0002, SCHLEV0005).
   Eseguire in SSMS su Q3 come amministratore. Legge solo tabelle di codici, nessun dato di persone. Risultato: tabella, colonna. */
USE [Q3];
SET NOCOUNT ON;
CREATE TABLE #r (tabella sysname, colonna sysname, esempio nvarchar(200));
DECLARE @t sysname, @c sysname, @sql nvarchar(max);
DECLARE cur CURSOR FOR
  SELECT t.name, c.name FROM sys.tables t JOIN sys.columns c ON c.object_id = t.object_id
  JOIN sys.types y ON y.user_type_id = c.user_type_id
  WHERE t.name LIKE 'MYQBT[_]%' AND t.name NOT IN ('MYQBT_EMPLYE','MYQBT_EMPVAR')
    AND y.name IN ('varchar','nvarchar','char','nchar') AND c.max_length BETWEEN 5 AND 100;
OPEN cur; FETCH NEXT FROM cur INTO @t, @c;
WHILE @@FETCH_STATUS = 0
BEGIN
  SET @sql = N'IF EXISTS (SELECT 1 FROM dbo.' + QUOTENAME(@t) + N' WHERE ' + QUOTENAME(@c)
           + N' IN (''EMPCNT1'',''CTRDRT0002'',''EMPCLS0001'',''EMPQUL0002'',''SCHLEV0005'')) INSERT #r VALUES ('''
           + @t + N''',''' + @c + N''',NULL)';
  BEGIN TRY EXEC (@sql); END TRY BEGIN CATCH END CATCH;
  FETCH NEXT FROM cur INTO @t, @c;
END
CLOSE cur; DEALLOCATE cur;
SELECT tabella, colonna FROM #r ORDER BY 1, 2;
DROP TABLE #r;
