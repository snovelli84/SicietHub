/* Quartaevo (SICIET HR, scheda dipendente): colonne in piu' di MYQBT_EMPLYE, SOLA LETTURA.
   Eseguire in SSMS come amministratore sul database Q3. Si puo' rieseguire senza danni.
   NON inclusi di proposito: gravidanza, puerperio, disabilita', figli, stato civile, servizio militare,
   dati sanitari, IBAN/costi, fotografia, curriculum. Nessuna retribuzione.
   Le colonne UID_/KEY_ contengono CODICI: la parte 2 serve a trovare le tabelle che li traducono. */
USE [Q3];
GO
/* 1) colonne anagrafiche, di rapporto e di inquadramento */
GRANT SELECT ON dbo.MYQBT_EMPLYE (
    TXT_ID_NUMBER, TXT_INITIALS,                                   -- matricola, sigla
    DT_BIRTH, TXT_BIRTH_PLACE, TXT_BIRTH_PROVINCE, TXT_CITIZENSHIP, UID_GENDER,
    TXT_ADDRESS, TXT_STREET_NUM, TXT_TOWN, TXT_ZIP, TXT_PROVINCE,   -- residenza
    TXT_MOBILE_PHONE, TXT_EMAIL, TXT_VAT,                           -- contatti, codice fiscale/P.IVA
    UID_SCHOL_LEVEL,                                                -- titolo di studio
    UID_CONTRACT, KEY_EMP_CONTRACT, UID_CON_DURATION,               -- contratto, tipo, durata
    UID_WORK_LEVEL, UID_CLASSIFICATION, UID_COMPANY_QUAL,           -- livello, inquadramento, qualifica
    FLG_TRIAL_PERIOD, DT_TRIAL_PERIOD, N_ANNUAL_HOURS,              -- prova, ore annue
    KEY_DEPARTMENT, KEY_PLANT, KEY_COST_CENTER, TXT_ORGANIZATION, UID_SHIFT) TO [siciet_dashboard];
GO
/* 2) SOLO STRUTTURA: quali tabelle contengono i codici (livello, contratto, reparto, sede...)
      Incollare il risultato (due tabelle) a Claude. Non legge dati di persone. */
SELECT t.name AS tabella, COUNT(*) AS colonne
FROM sys.tables t JOIN sys.columns c ON c.object_id = t.object_id
WHERE t.name LIKE 'MYQBT[_]%' AND t.name NOT LIKE '%DET[_]%'
  AND EXISTS (SELECT 1 FROM sys.columns x WHERE x.object_id = t.object_id AND x.name = 'DES_INSTANCE')
GROUP BY t.name ORDER BY t.name;
GO
SELECT 'MYQBT_EMPLYE' AS tabella, c.name AS colonna
FROM sys.columns c WHERE c.object_id = OBJECT_ID('dbo.MYQBT_EMPLYE') AND c.name IN
 ('UID_WORK_LEVEL','UID_CLASSIFICATION','UID_COMPANY_QUAL','UID_CONTRACT','KEY_EMP_CONTRACT','UID_CON_DURATION',
  'KEY_DEPARTMENT','KEY_PLANT','KEY_COST_CENTER','UID_SHIFT','UID_SCHOL_LEVEL','UID_GENDER');
GO
/* 3) tabelle dei codici (solo descrizioni, nessun dato di persone) */
GRANT SELECT ON dbo.MYQBT_CTRCTS (COD_AZIENDA, COD_CICLO, REV_CICLO, COD_RIFERIMENTO, TEST_, UID_INSTANCE, DES_INSTANCE) TO [siciet_dashboard];
GRANT SELECT ON dbo.MYQBT_DEPT   (COD_AZIENDA, COD_CICLO, REV_CICLO, COD_RIFERIMENTO, TEST_, UID_INSTANCE, DES_INSTANCE) TO [siciet_dashboard];
GRANT SELECT ON dbo.MYQBT_PLANT  (COD_AZIENDA, COD_CICLO, REV_CICLO, COD_RIFERIMENTO, TEST_, UID_INSTANCE, DES_INSTANCE) TO [siciet_dashboard];
GRANT SELECT ON dbo.MYQBT_CSTCNT (COD_AZIENDA, COD_CICLO, REV_CICLO, COD_RIFERIMENTO, TEST_, UID_INSTANCE, DES_INSTANCE) TO [siciet_dashboard];
GRANT SELECT ON dbo.MYQBT_SHFT   (COD_AZIENDA, COD_CICLO, REV_CICLO, COD_RIFERIMENTO, TEST_, UID_INSTANCE, DES_INSTANCE) TO [siciet_dashboard];
GRANT SELECT ON dbo.MYQBT_HRQUAL (COD_AZIENDA, COD_CICLO, REV_CICLO, COD_RIFERIMENTO, TEST_, UID_INSTANCE, DES_INSTANCE) TO [siciet_dashboard];
GRANT SELECT ON dbo.MYQBT_HRJBTP (COD_AZIENDA, COD_CICLO, REV_CICLO, COD_RIFERIMENTO, TEST_, UID_INSTANCE, DES_INSTANCE) TO [siciet_dashboard];
GO
