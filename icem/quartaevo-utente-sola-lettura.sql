/* Quartaevo (SICIETW19EVO2): accesso in SOLA LETTURA per SICIET HR, solo le colonne elencate.
   Esclusi: dati sanitari (visite, idoneita', limitazioni, prescrizioni), gravidanza, disabilita', indirizzi,
   contatti, costi. Delle visite mediche NON si legge niente.
   Eseguire in SSMS come amministratore, DOPO aver scritto una password nuova al posto di SCRIVI_QUI_LA_PASSWORD.
   Non salvare il file con la password dentro. Si puo' rieseguire senza danni. */
IF SERVERPROPERTY('IsIntegratedSecurityOnly') = 1
    RAISERROR('Il server accetta solo utenti Windows: fermarsi qui e avvisare.', 20, 1) WITH LOG;
GO
USE [master];
GO
IF SUSER_ID(N'siciet_dashboard') IS NULL
    CREATE LOGIN [siciet_dashboard] WITH PASSWORD = N'SCRIVI_QUI_LA_PASSWORD', DEFAULT_DATABASE = [Q3], CHECK_POLICY = ON, CHECK_EXPIRATION = OFF;
GO
USE [Q3];
GO
IF USER_ID(N'siciet_dashboard') IS NULL CREATE USER [siciet_dashboard] FOR LOGIN [siciet_dashboard];
GO
/* persone: nome, assunzione, cessazione, attivo */
GRANT SELECT ON dbo.MYQBT_EMPLYE (COD_AZIENDA, COD_CICLO, REV_CICLO, COD_RIFERIMENTO, STATO_CORRENTE, TEST_, UID_INSTANCE,
    TXT_NAME, TXT_SURNAME, KEY_HR, KEY_JOB, DT_EMPLOYMENT, DT_CONTRACT_END, DT_TERMINATION, FLG_ACTIVE, FLG_EXTERNAL) TO [siciet_dashboard];
/* fascicolo: collega la persona a mansioni e competenze */
GRANT SELECT ON dbo.MYQBT_HRDSSR (COD_AZIENDA, COD_CICLO, REV_CICLO, COD_RIFERIMENTO, STATO_CORRENTE, TEST_, UID_INSTANCE,
    TXT_NAME, TXT_SURNAME, KEY_EMPLOYEE, UID_EMPLOYEE) TO [siciet_dashboard];
/* mansioni */
GRANT SELECT ON dbo.MYQBT_HRDSSRDET_JOB (COD_AZIENDA, COD_CICLO, REV_CICLO, COD_RIFERIMENTO, POS, TEST_,
    KEY_JOB, DT_JOB_START, DT_JOB_END, FLG_JOB_ARC, FLG_PRIMARY_JOB) TO [siciet_dashboard];
GRANT SELECT ON dbo.MYQBT_HRJOB (COD_AZIENDA, COD_CICLO, REV_CICLO, COD_RIFERIMENTO, STATO_CORRENTE, TEST_, UID_INSTANCE, DES_INSTANCE) TO [siciet_dashboard];
/* competenze e abilitazioni con scadenza */
GRANT SELECT ON dbo.MYQBT_HRDSSRDET_SKILL (COD_AZIENDA, COD_CICLO, REV_CICLO, COD_RIFERIMENTO, POS, TEST_,
    KEY_SKILL, DT_SKILL, DT_SKILL_DUE, FLG_QUALIFIED, FLG_DEACTIVATE) TO [siciet_dashboard];
GRANT SELECT ON dbo.MYQBT_HRSKIL (COD_AZIENDA, COD_CICLO, REV_CICLO, COD_RIFERIMENTO, STATO_CORRENTE, TEST_, UID_INSTANCE, DES_INSTANCE,
    N_VALIDITY, N_VALIDITY_FREQ) TO [siciet_dashboard];
/* corsi frequentati */
GRANT SELECT ON dbo.MYQBT_TRGCRS (COD_AZIENDA, COD_CICLO, REV_CICLO, COD_RIFERIMENTO, STATO_CORRENTE, TEST_, UID_INSTANCE, DES_INSTANCE,
    DT_START, DT_END, N_DURATION) TO [siciet_dashboard];
GRANT SELECT ON dbo.MYQBT_TRGCRSDET_ATD (COD_AZIENDA, COD_CICLO, REV_CICLO, COD_RIFERIMENTO, POS, TEST_,
    KEY_ATTENDEE, UID_ATD_PASSED, FLG_ATTENDANCE, FLG_WITHDRAWN) TO [siciet_dashboard];
GO
/* controllo: solo CONNECT e SELECT */
SELECT permission_name, state_desc, COUNT(*) AS quanti FROM sys.database_permissions
 WHERE grantee_principal_id = USER_ID(N'siciet_dashboard') GROUP BY permission_name, state_desc;
GO
