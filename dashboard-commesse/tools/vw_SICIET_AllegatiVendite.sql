-- Vista gemella di vw_SICIET_AllegatiAcquisti, per i PDF delle fatture di VENDITA.
-- Da eseguire una volta, con un utente che può creare viste e dare permessi, nel database DMS di SICIET.
-- Espone solo fatture, note di credito e fatture di acconto: nessun altro documento archiviato.
USE SICIET_DMS_M4;
GO
CREATE VIEW dbo.vw_SICIET_AllegatiVendite
AS
SELECT a.AttachmentID,
       e.DocNamespace,
       e.PrimaryKeyValue,            -- es. 'SaleDocId:83061;'
       a.ArchivedDocID,
       d.Name,
       d.ExtensionType,
       d.Size,
       a.IsMainDoc,
       a.TBCreated,
       c.BinaryContent
FROM dbo.DMS_Attachment a
JOIN dbo.DMS_ErpDocument e       ON e.ErpDocumentID = a.ErpDocumentID
JOIN dbo.DMS_ArchivedDocument d  ON d.ArchivedDocID = a.ArchivedDocID
JOIN dbo.DMS_ArchivedDocContent c ON c.ArchivedDocID = a.ArchivedDocID
WHERE e.DocNamespace IN ('Document.ERP.Sales.Documents.Invoice',
                         'Document.ERP.Sales.Documents.CreditNote',
                         'Document.ERP.Sales.Documents.InvoiceForAdvance');
GO
-- Stesso utente che oggi legge vw_SICIET_AllegatiAcquisti (verifica il nome se Pagamenti usa un'utenza diversa).
GRANT SELECT ON dbo.vw_SICIET_AllegatiVendite TO siciet_dashboard;
GO
-- Controllo: deve restituire circa 3.600 righe e nessuna riga di altri tipi di documento.
-- SELECT DocNamespace, COUNT(*) FROM dbo.vw_SICIET_AllegatiVendite GROUP BY DocNamespace;

-- ICEM: stessa cosa nel database ICEM_DMS_M4 (cambia solo USE e l'utente, se diverso).
