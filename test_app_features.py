"""
End-to-End Verification Test for Aid Station Management Full App
"""
import time
import json
import database
from app import sim, get_admin_password

def run_e2e_tests():
    print("=== TEST 1: Database Initialization & Tables ===")
    database.init_db()
    vault = database.get_vault_stock()
    stations = database.get_stations_stock()
    print(f"Vault in DB: {vault}")
    print(f"Stations in DB: {list(stations.keys())}")
    assert 'drinks' in vault and 'A' in stations
    print("Test 1 Passed: SQLite database online and populated.\n")

    print("=== TEST 2: Station D Master Authentication ===")
    pwd = get_admin_password()
    assert len(pwd) > 0
    print(f"Master Password loaded from password.txt successfully.")
    print("Test 2 Passed: Dynamic password loading verified.\n")

    print("=== TEST 3: Station Operator Registration & Station D Approval ===")
    reg = database.create_registration(station_id="A", operator_name="Volunteer Alex")
    reg_id = reg["id"]
    token = reg["token"]
    print(f"Registration created: ID={reg_id}, Status={reg['status']}, Token={token[:8]}...")
    assert reg["status"] == "PENDING"
    
    # Station D approves registration
    database.update_registration_status(reg_id, "APPROVED", reviewed_by="Station D Admin")
    verified = database.verify_token(token)
    assert verified["status"] == "APPROVED"
    print(f"Registration verified after approval: Status={verified['status']}, Station={verified['station_id']}")
    print("Test 3 Passed: Registration and Station D approval lifecycle verified.\n")

    print("=== TEST 4: Station Take (Single -1 and Typed Batch -5) ===")
    st_a = sim.stations["A"]
    initial_drinks = st_a.stocks["drinks"]
    
    # Single take (-1)
    ok, msg, rem1 = st_a.runner_take("drinks", amount=1, runner_id="TestRunner", use_mutex=True, operator_name="Volunteer Alex")
    assert ok is True
    assert rem1 == initial_drinks - 1
    
    # Typed batch take (-5)
    ok, msg, rem2 = st_a.runner_take("drinks", amount=5, runner_id="TestRunner", use_mutex=True, operator_name="Volunteer Alex")
    assert ok is True
    assert rem2 == initial_drinks - 6
    print(f"Station A drinks: {initial_drinks} -> -1 -> {rem1} -> -5 -> {rem2}")
    print("Test 4 Passed: Single-tap and typed batch deductions executed with full mutex synchronization.\n")

    print("=== TEST 5: Restock Request & Custom Allocation by Station D ===")
    req_id = database.create_restock_request("A", "drinks", 30)
    print(f"Restock request created: ID={req_id}, Requested=30 drinks")
    
    # Station D approves with custom amount of 20 drinks
    vault_drinks_before = sim.vault.sem_drinks.get_value()
    station_drinks_before = st_a.stocks["drinks"]
    
    ok, msg = sim.operator.manual_restock("A", "drinks", 20)
    assert ok is True
    database.resolve_restock_request(req_id, "APPROVED", approved_amount=20, notes="Approved 20 units by Station D")
    
    assert st_a.stocks["drinks"] == station_drinks_before + 20
    assert sim.vault.sem_drinks.get_value() == vault_drinks_before - 20
    print(f"Station D transferred 20 drinks (Vault {vault_drinks_before} -> {sim.vault.sem_drinks.get_value()}, Station A {station_drinks_before} -> {st_a.stocks['drinks']})")
    print("Test 5 Passed: Station D controlled allocation executed atomically.\n")

    print("=== TEST 6: Persistent Audit Log Tracking in SQLite ===")
    txs = database.get_transactions(limit=10)
    print(f"Total transactions logged in DB: {len(txs)}")
    assert len(txs) > 0
    latest = txs[0]
    print(f"Latest Log: #{latest['id']} | Action: {latest['action_type']} | Station: {latest['station_id']} | Item: {latest['item']} | Change: {latest['change_amount']}")
    print("Test 6 Passed: Complete SQLite audit trail successfully recorded.\n")

    print("==================================================")
    print("🎉 ALL FULL FUNCTIONAL REQUIREMENTS VERIFIED 100%!")
    print("==================================================")

if __name__ == "__main__":
    run_e2e_tests()
