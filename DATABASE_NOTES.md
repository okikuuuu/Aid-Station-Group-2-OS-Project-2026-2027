# Database & Data Tracking Architecture (`database.py`)

This document explains how persistent data tracking and inventory auditing work in the **Aid Station Resource Management** application.

---

## 1. Storage Engine & Thread Safety
- **Database File:** `aid_station.db` (SQLite 3, initialized automatically by `init_db()` on server startup).
- **Concurrency Protection (`db_lock`):** Because multiple runner threads, station requests, and Station D restock operations run simultaneously, `database.py` wraps every SQLite read/write in a dedicated `threading.Lock()` (`db_lock`).
- **Two-Layer Synchronization:**
  1. **In-Memory OS Locks:** Station Mutexes (`AidStation.mutex`), Vault Mutex (`CentralVault.mutex`), and Counting Semaphores (`TrackedSemaphore`) serialize concurrent stock changes in memory.
  2. **Database Persistence:** Immediately after an atomic memory update succeeds, `sync_to_db()` and `log_transaction()` commit the new balance and audit record to `aid_station.db`. Even if the server restarts, `SimulationManager.__init__()` re-hydrates the Vault and Stations directly from SQLite.

---

## 2. Database Tables

| Table | Purpose |
| :--- | :--- |
| **`vault`** | Stores the current master reserve counts (`drinks`, `snacks`, `meds`) and `updated_at` timestamp for the Central Vault (`id = 1`). |
| **`stations`** | Stores each Aid Station (`A`, `B`, `C`), its name, current item counts, and low-stock alert thresholds (`thresh_drinks`, `thresh_snacks`, `thresh_meds`). |
| **`station_registrations`** | Tracks volunteer join requests (`station_id`, `operator_name`, `token`, `status`: `PENDING`, `APPROVED`, or `REJECTED`). Deleting a record via `delete_registration()` immediately revokes that user's token. |
| **`restock_requests`** | Stores formal restock requests submitted by Stations A, B, or C (`requested_amount`, `approved_amount`, `status`, `notes`). |
| **`audit_transactions`** | Permanent append-only audit log of every inventory movement and access change. |

---

## 3. What `audit_transactions` Records
Every action calls `log_transaction(...)` and records:
- **`id` & `timestamp`**: Sequential transaction ID and exact UTC/SQLite timestamp.
- **`station_id`**: `A`, `B`, `C`, or `VAULT`.
- **`item`**: `drinks`, `snacks`, `meds`, `ALL`, or `ACCESS`.
- **`change_amount`**: Negative for deductions (`-1`, `-5`), positive for restocks/replenishments (`+20`, `+50`), `0` for access/declined events.
- **`balance_after`**: Exact remaining stock immediately after the atomic operation.
- **`action_type`**: e.g., `TAKE_SINGLE`, `TAKE_BATCH`, `WITHDRAW_TO_STATION`, `RESTOCK_APPLIED`, `RESTOCK_DECLINED`, `VAULT_REPLENISH`, `VAULT_RESET`, `OPERATOR_REMOVED`.
- **`performed_by` & `details`**: The volunteer name, thread ID, or `Station D` operator who performed the action.

---

## 4. Access Control & Export
- **Station D Exclusive Access:** The endpoints `/api/database/transactions` and `/api/database/export_csv` require a valid Station D admin Bearer token (`is_admin()`). Stations A, B, and C receive `401 Unauthorized` if they attempt to query the database.
- **CSV Export:** Station D can download the full audit log (`aid_station_audit_log.csv`) directly from the **Database Audit & Tracking** tab.
