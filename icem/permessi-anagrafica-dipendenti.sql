/* SICIET HR: lettura della scheda dipendente (IM_Employees), SOLO le colonne indicate, in SICIET e ICEM.
   Restano esclusi indirizzo, codice fiscale, documenti, telefoni, email, login. Da eseguire in SSMS come amministratore.
   Si puo' rieseguire senza danni. */
/* Il costo orario e' unico: OrdinaryCost (lo straordinario non viene gestito). */
USE [SICIET_M4];
GO
GRANT SELECT ON dbo.IM_Employees (Employee, Name, Qualification, OrdinaryCost, Disabled, EmployeeCtg) TO [siciet_dashboard];
GRANT SELECT ON dbo.IM_EmployeesCtg (Category, Description) TO [siciet_dashboard];
GO
USE [ICEM_M4];
GO
GRANT SELECT ON dbo.IM_Employees (Employee, Name, Qualification, OrdinaryCost, Disabled, EmployeeCtg) TO [siciet_dashboard];
GRANT SELECT ON dbo.IM_EmployeesCtg (Category, Description) TO [siciet_dashboard];
GO
