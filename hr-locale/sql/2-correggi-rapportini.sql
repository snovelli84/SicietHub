/* SCRIVE in Mago. Prima: copia di sicurezza di SICIET_M4 e nessuno al lavoro sui rapportini.
   Corregge solo il nome sulle righe dei rapportini del dipendente S2520: ore, costi e commesse non cambiano.
   Se il numero di righe modificate non e' quello atteso, annulla tutto. */
USE [SICIET_M4];
SET XACT_ABORT ON;
BEGIN TRANSACTION;
    DECLARE @attese int = (SELECT COUNT(*) FROM dbo.IM_WorkingReportsDetails WITH (UPDLOCK, HOLDLOCK)
                           WHERE Employee = 'S2520' AND Name = 'MANCO MARIO');
    UPDATE dbo.IM_WorkingReportsDetails SET Name = 'MANCA MARIO'
     WHERE Employee = 'S2520' AND Name = 'MANCO MARIO';
    DECLARE @fatte int = @@ROWCOUNT;
    IF @fatte = @attese AND @fatte BETWEEN 1 AND 400
    BEGIN COMMIT; PRINT CONCAT('Corrette ', @fatte, ' righe.'); END
    ELSE
    BEGIN ROLLBACK; PRINT CONCAT('ANNULLATO: attese ', @attese, ', modificate ', @fatte, '.'); END
/* controllo: deve restare un solo nome */
SELECT Name, COUNT(*) AS righe FROM dbo.IM_WorkingReportsDetails WHERE Employee = 'S2520' GROUP BY Name;
