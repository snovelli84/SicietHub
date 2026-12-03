/* ICEM: accesso in SOLA LETTURA per i servizi sul Mac mini.
   Da eseguire in SSMS sull'istanza 192.168.1.13 (SQL2022) con un utente amministratore.
   Riusa l'accesso «siciet_dashboard» di SICIET (nessuna password nuova) con gli stessi permessi.
   L'unico oggetto creato e' la vista degli allegati nel DMS, uguale a quella di SICIET.
   Si puo' rieseguire senza danni. Le righe «MANCA ...» nei messaggi vanno comunicate. */
USE [ICEM_M4];
GO
IF USER_ID(N'siciet_dashboard') IS NULL
    CREATE USER [siciet_dashboard] FOR LOGIN [siciet_dashboard];
ELSE
    ALTER USER [siciet_dashboard] WITH LOGIN = [siciet_dashboard];
GO
DECLARE @nome sysname, @sql nvarchar(400);
DECLARE c CURSOR LOCAL FAST_FORWARD FOR SELECT v FROM (VALUES
    (N'AN_FinancialEntries'),
    (N'AN_PureForecastFE'),
    (N'AN_PureForecastFEDetails'),
    (N'IM_JobsCostsRevenuesSummary'),
    (N'IM_JobsHistoryStates'),
    (N'IM_JobsSummary'),
    (N'IM_WorkingReports'),
    (N'IM_WorkingReportsDetails'),
    (N'MA_Banks'),
    (N'MA_ChartOfAccounts'),
    (N'MA_ChartOfAccountsBalances'),
    (N'MA_CustSupp'),
    (N'MA_EIParameters'),
    (N'MA_EI_ITParameters'),
    (N'MA_InventoryEntries'),
    (N'MA_JobGroups'),
    (N'MA_Jobs'),
    (N'MA_JournalEntries'),
    (N'MA_JournalEntriesGLDetail'),
    (N'MA_PurchaseDoc'),
    (N'MA_PurchaseDocDetail'),
    (N'MA_PurchaseDocReferences'),
    (N'MA_PurchaseDocSummary'),
    (N'MA_PyblsRcvbls'),
    (N'MA_PyblsRcvblsDetails'),
    (N'MA_SaleDoc'),
    (N'MA_SaleDocDetail'),
    (N'MA_SaleDocPymtSched'),
    (N'MA_SaleOrd'),
    (N'MA_SaleOrdDetails'),
    (N'Vw_EstrattoContoVariantiFATT'),
    (N'Vw_MA_PyblsRcvblsDetails')) AS t(v);
OPEN c; FETCH NEXT FROM c INTO @nome;
WHILE @@FETCH_STATUS = 0
BEGIN
    IF OBJECT_ID(N'dbo.' + @nome) IS NULL
        PRINT N'MANCA in ICEM_M4: ' + @nome;
    ELSE
    BEGIN
        SET @sql = N'GRANT SELECT ON dbo.' + QUOTENAME(@nome) + N' TO [siciet_dashboard];';
        EXEC (@sql);
    END
    FETCH NEXT FROM c INTO @nome;
END
CLOSE c; DEALLOCATE c;
GO
/* la password della posta non deve essere leggibile */
IF COL_LENGTH(N'dbo.MA_EI_ITParameters', N'EMailPassword') IS NOT NULL
    DENY SELECT ON dbo.MA_EI_ITParameters (EMailPassword) TO [siciet_dashboard];
GO
USE [ICEM_DMS_M4];
GO
IF USER_ID(N'siciet_dashboard') IS NULL
    CREATE USER [siciet_dashboard] FOR LOGIN [siciet_dashboard];
ELSE
    ALTER USER [siciet_dashboard] WITH LOGIN = [siciet_dashboard];
GO
DECLARE @nome sysname, @sql nvarchar(400);
DECLARE c CURSOR LOCAL FAST_FORWARD FOR SELECT v FROM (VALUES
    (N'DMS_Attachment'),
    (N'DMS_ArchivedDocument'),
    (N'DMS_Collection'),
    (N'DMS_ErpDocument')) AS t(v);
OPEN c; FETCH NEXT FROM c INTO @nome;
WHILE @@FETCH_STATUS = 0
BEGIN
    IF OBJECT_ID(N'dbo.' + @nome) IS NULL
        PRINT N'MANCA in ICEM_DMS_M4: ' + @nome;
    ELSE
    BEGIN
        SET @sql = N'GRANT SELECT ON dbo.' + QUOTENAME(@nome) + N' TO [siciet_dashboard];';
        EXEC (@sql);
    END
    FETCH NEXT FROM c INTO @nome;
END
CLOSE c; DEALLOCATE c;
GO
IF OBJECT_ID(N'dbo.vw_SICIET_AllegatiAcquisti') IS NULL
    EXEC (N'CREATE VIEW dbo.vw_SICIET_AllegatiAcquisti AS
SELECT a.AttachmentID, e.DocNamespace, e.PrimaryKeyValue, d.ArchivedDocID,
       d.Name, d.ExtensionType, d.Size, a.IsMainDoc, a.TBCreated, c.BinaryContent
FROM dbo.DMS_Attachment a
JOIN dbo.DMS_ErpDocument      e ON e.ErpDocumentID = a.ErpDocumentID
JOIN dbo.DMS_ArchivedDocument d ON d.ArchivedDocID = a.ArchivedDocID
JOIN dbo.DMS_ArchivedDocContent c ON c.ArchivedDocID = a.ArchivedDocID
WHERE e.DocNamespace IN (''Document.ERP.Purchases.Documents.Invoice'',
                         ''Document.ERP.Purchases.Documents.CreditNotes'',
                         ''Document.ERP.PurchaseOrders.Documents.PurchaseOrd'');');
GO
GRANT SELECT ON dbo.vw_SICIET_AllegatiAcquisti TO [siciet_dashboard];
GO
/* controllo: permessi assegnati (devono essere solo CONNECT e SELECT, piu' un DENY su EMailPassword) */
SELECT N'ICEM_M4' AS db, permission_name, state_desc, COUNT(*) AS quanti FROM ICEM_M4.sys.database_permissions
 WHERE grantee_principal_id = (SELECT principal_id FROM ICEM_M4.sys.database_principals WHERE name = N'siciet_dashboard')
 GROUP BY permission_name, state_desc
UNION ALL
SELECT N'ICEM_DMS_M4', permission_name, state_desc, COUNT(*) FROM ICEM_DMS_M4.sys.database_permissions
 WHERE grantee_principal_id = (SELECT principal_id FROM ICEM_DMS_M4.sys.database_principals WHERE name = N'siciet_dashboard')
 GROUP BY permission_name, state_desc;
GO
