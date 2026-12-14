# ESONE test-data reset

The owner explicitly requested removal of all disposable test records and all users except the existing Super Admin on 14 December 2026. Existing application features, company policies, logos, provider configuration and Super Admin credentials remain intact.

The reset utility has no HTTP endpoint. With no `ESONE_FRESH_START_MODE`, it does nothing. Rollout has three phases on the existing service:

1. Save mode `plan` and a unique `ESONE_FRESH_START_ID`, then deploy. HTTP business operations return maintenance responses and attendance/push clocks stay stopped. Startup logs only table counts and candidate administrator IDs/emails. Check the exact table inventory and the single existing active administrator before proceeding. Wait for the maintenance deployment to replace the old instance.
2. Save mode `execute`, the reviewed `ESONE_FRESH_START_ADMIN_ID`, and exact confirmation `CLEAR_TEST_DATA_KEEP_ONLY_SUPER_ADMIN`, with the same request ID. Rotate the session signing key to invalidate earlier sessions without changing passwords. The next deploy takes exclusive database table locks and clears every registered operational table plus other users in one transaction. Unknown/missing tables, invalid administrator, lock timeout or any verification failure aborts the entire transaction. Administrator fields are compared unchanged. Existing `web_push_keys` are application configuration and are retained.
3. Verify zero business records, one preserved user and unchanged administrator credentials from the reset result. Clear all four `ESONE_FRESH_START_*` controls and deploy normally. Check health/readiness and the sign-in page.

The only retained finance-counter rows use the reserved `FRESH_START:` prefix and record the request ID/administrator ID to prevent a restart from repeating the reset. These contain no test content or credentials. Invoice/receipt/stock counters are cleared. Database identity sequences are not rewound, preventing reuse of old employee/business links. Photos and imported documents are stored in the cleared database tables; they are not external upload files.

The Super Admin uses the same email/password after maintenance, with a fresh sign-in and automatic administrator device bootstrap. All other old accounts fail sign-in. Deleted test records are not copied into a new application backup by this operation.

Verification includes a synthetic row in every registered table with SQLite foreign keys enforced, complete reset, exact credential/config preservation, rollback after a simulated late failure, refusal of unknown tables, read-only planning, replay protection after new records exist, inert default configuration, maintenance/clock controls, and actual password sign-in behavior.
