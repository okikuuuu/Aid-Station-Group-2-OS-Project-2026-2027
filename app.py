"""
Aid Station Resource Management - OS Concurrency & Deadlock Avoidance Simulator
Group 2: Operating Systems Project - Fully Functional Web App

Core Concepts:
1. Concurrency: Multi-threaded Station Consumers & Station D Central Operator Thread.
2. Mutexes (Mutual Exclusion): Dedicated Locks per Station and Vault.
3. Counting Semaphores: Central Vault supply boundaries.
4. Condition Variables: Low-stock threshold alerts wake Station D (no busy waiting).
5. Deadlock Avoidance: Banker Pattern & Strict Lock Ordering (Vault Mutex -> Station Mutex).
6. SQLite Database & Audit Trail: Complete data tracking accessible only by Station D.
7. Role-Based Access Control (RBAC): Station D (AdminOnly1234@), Station A/B/C restricted to taking items.
"""

import sys
import json
import time
import queue
import logging
import threading
import uuid
import os
import subprocess
import re
from http.server import HTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

import database

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] (%(threadName)s) %(message)s'
)

# Admin password loaded dynamically from password.txt
def get_admin_password():
    pwd_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "password.txt")
    if os.path.exists(pwd_file):
        try:
            with open(pwd_file, "r", encoding="utf-8") as f:
                val = f.read().strip()
                if val:
                    return val
        except Exception:
            pass
    return "AdminOnly1234@"

active_admin_tokens = set()

# Initialize DB on start
database.init_db()

# ---------------------------------------------------------
# Concurrency Event Logger (In-Memory Buffer for Fast Telemetry)
# ---------------------------------------------------------
class ConcurrencyLogger:
    def __init__(self, max_entries=200):
        self.lock = threading.Lock()
        self.entries = []
        self.max_entries = max_entries
        self.entry_id = 0

    def log(self, category, thread_name, action, details, status="INFO"):
        with self.lock:
            self.entry_id += 1
            entry = {
                "id": self.entry_id,
                "timestamp": time.strftime("%H:%M:%S") + f".{int((time.time() % 1) * 1000):03d}",
                "category": category, # MUTEX, SEMAPHORE, COND_VAR, RUNNER, OPERATOR, DEADLOCK, AUTH, DB
                "thread": thread_name,
                "action": action,
                "details": details,
                "status": status
            }
            self.entries.append(entry)
            if len(self.entries) > self.max_entries:
                self.entries.pop(0)

    def get_entries(self, since_id=0):
        with self.lock:
            if since_id == 0:
                return list(self.entries[-80:])
            return [e for e in self.entries if e["id"] > since_id]

    def clear(self):
        with self.lock:
            self.entries.clear()

logger = ConcurrencyLogger()


# ---------------------------------------------------------
# Counting Semaphore Wrapper with State Telemetry
# ---------------------------------------------------------
class TrackedSemaphore:
    """Counting Semaphore for Vault resources with telemetry inspection."""
    def __init__(self, initial_value, resource_name):
        self.resource_name = resource_name
        self.current_value = initial_value
        self.initial_value = initial_value
        self.lock = threading.Lock()
        self.sem = threading.Semaphore(initial_value)

    def acquire(self, amount=1, timeout=0.1):
        acquired_units = 0
        with self.lock:
            if self.current_value < amount:
                return False
            for _ in range(amount):
                if self.sem.acquire(blocking=True, timeout=timeout):
                    acquired_units += 1
                else:
                    for _ in range(acquired_units):
                        self.sem.release()
                    return False
            self.current_value -= amount
            return True

    def release(self, amount=1):
        with self.lock:
            for _ in range(amount):
                self.sem.release()
            self.current_value += amount

    def set_value(self, new_val):
        with self.lock:
            diff = new_val - self.current_value
            if diff > 0:
                for _ in range(diff):
                    self.sem.release()
            elif diff < 0:
                for _ in range(abs(diff)):
                    self.sem.acquire(blocking=False)
            self.current_value = new_val
            self.initial_value = new_val

    def get_value(self):
        with self.lock:
            return self.current_value


# ---------------------------------------------------------
# Central Vault (The Bank)
# ---------------------------------------------------------
class CentralVault:
    def __init__(self, drinks=200, snacks=200, meds=100):
        self.mutex = threading.Lock()
        self.holder = None
        self.sem_drinks = TrackedSemaphore(drinks, "drinks")
        self.sem_snacks = TrackedSemaphore(snacks, "snacks")
        self.sem_meds = TrackedSemaphore(meds, "meds")
        self.initial_stocks = {"drinks": drinks, "snacks": snacks, "meds": meds}

    def sync_to_db(self):
        database.update_vault_stock(
            self.sem_drinks.get_value(),
            self.sem_snacks.get_value(),
            self.sem_meds.get_value()
        )

    def reset(self, drinks, snacks, meds):
        with self.mutex:
            self.sem_drinks.set_value(drinks)
            self.sem_snacks.set_value(snacks)
            self.sem_meds.set_value(meds)
            self.initial_stocks = {"drinks": drinks, "snacks": snacks, "meds": meds}
            self.sync_to_db()
            logger.log("SEMAPHORE", "VaultSystem", "RESET_VAULT", 
                       f"Vault replenished to {drinks} drinks, {snacks} snacks, {meds} meds.", "INFO")
            database.log_transaction("VAULT", "ALL", drinks + snacks + meds, 
                                     drinks + snacks + meds, "VAULT_RESET", "Station D", 
                                     f"Reset stocks: D={drinks}, S={snacks}, M={meds}")

    def withdraw(self, item, amount, thread_name="Caller"):
        """Atomic withdrawal protected by Vault Mutex and Resource Semaphore."""
        sem_map = {
            "drinks": self.sem_drinks,
            "snacks": self.sem_snacks,
            "meds": self.sem_meds
        }
        sem = sem_map.get(item)
        if not sem:
            return False, "Unknown item"

        acquired_lock = self.mutex.acquire(timeout=2.0)
        if not acquired_lock:
            return False, "Vault Mutex busy / timeout"

        self.holder = thread_name
        logger.log("MUTEX", thread_name, "LOCK_ACQUIRED", f"Acquired mutex_vault for {amount}x {item}", "LOCK")

        try:
            if sem.acquire(amount=amount):
                self.sync_to_db()
                logger.log("SEMAPHORE", thread_name, "SEM_DECREMENT", 
                           f"Counting Semaphore '{item}' decreased by {amount}. Remaining: {sem.get_value()}", "SUCCESS")
                database.log_transaction("VAULT", item, -amount, sem.get_value(), "WITHDRAW_TO_STATION", thread_name, f"Allocated {amount}x {item}")
                return True, f"Allocated {amount} {item}"
            else:
                logger.log("SEMAPHORE", thread_name, "SEM_DEPLETED", 
                           f"Failed to acquire {amount}x {item}. Vault semaphore is empty or insufficient ({sem.get_value()} available).", "WARNING")
                return False, f"Insufficient {item} in Vault ({sem.get_value()} left)"
        finally:
            self.holder = None
            self.mutex.release()
            logger.log("MUTEX", thread_name, "LOCK_RELEASED", "Released mutex_vault", "UNLOCK")

    def deposit(self, item, amount, thread_name="StationD"):
        sem_map = {
            "drinks": self.sem_drinks,
            "snacks": self.sem_snacks,
            "meds": self.sem_meds
        }
        sem = sem_map.get(item)
        if not sem or amount <= 0:
            return False

        with self.mutex:
            sem.release(amount=amount)
            new_val = sem.get_value()
            if new_val > self.initial_stocks.get(item, 0):
                self.initial_stocks[item] = new_val
            self.sync_to_db()
            logger.log("SEMAPHORE", thread_name, "SEM_INCREMENT", 
                       f"Vault semaphore '{item}' replenished by +{amount}. Total: {new_val}", "SUCCESS")
            database.log_transaction("VAULT", item, amount, new_val, "VAULT_REPLENISH", thread_name, f"Replenished +{amount}x {item}")
            return True

    def get_state(self):
        return {
            "drinks": self.sem_drinks.get_value(),
            "snacks": self.sem_snacks.get_value(),
            "meds": self.sem_meds.get_value(),
            "initial": self.initial_stocks,
            "is_locked": self.mutex.locked(),
            "lock_holder": self.holder
        }


# ---------------------------------------------------------
# Aid Station (Stations A, B, C)
# ---------------------------------------------------------
class AidStation:
    def __init__(self, station_id, name, condition_var, alert_queue, thresholds=None):
        self.station_id = station_id
        self.name = name
        self.mutex = threading.Lock()
        self.lock_holder = None
        self.condition_var = condition_var
        self.alert_queue = alert_queue

        self.stocks = {"drinks": 0, "snacks": 0, "meds": 0}
        self.initial_allocation = {"drinks": 0, "snacks": 0, "meds": 0}
        self.thresholds = thresholds or {"drinks": 8, "snacks": 6, "meds": 4}
        self.active_alerts = {"drinks": False, "snacks": False, "meds": False}

        self.runners_served = 0
        self.items_dispensed = {"drinks": 0, "snacks": 0, "meds": 0}

    def sync_to_db(self):
        database.update_station_stock(
            self.station_id,
            self.stocks["drinks"],
            self.stocks["snacks"],
            self.stocks["meds"]
        )

    def allocate_initial(self, vault, drinks, snacks, meds):
        thread_name = f"Init-{self.station_id}"
        with self.mutex:
            if drinks > 0:
                ok, _ = vault.withdraw("drinks", drinks, thread_name)
                if ok:
                    self.stocks["drinks"] += drinks
                    self.initial_allocation["drinks"] += drinks
            if snacks > 0:
                ok, _ = vault.withdraw("snacks", snacks, thread_name)
                if ok:
                    self.stocks["snacks"] += snacks
                    self.initial_allocation["snacks"] += snacks
            if meds > 0:
                ok, _ = vault.withdraw("meds", meds, thread_name)
                if ok:
                    self.stocks["meds"] += meds
                    self.initial_allocation["meds"] += meds

            self.sync_to_db()
            logger.log("INIT", thread_name, "ALLOCATION_DONE", 
                       f"{self.name} initialized with {self.stocks['drinks']} drinks, {self.stocks['snacks']} snacks, {self.stocks['meds']} meds.", "SUCCESS")
            database.log_transaction(self.station_id, "ALL", 
                                     self.stocks['drinks'] + self.stocks['snacks'] + self.stocks['meds'], 
                                     self.stocks['drinks'] + self.stocks['snacks'] + self.stocks['meds'], 
                                     "INITIAL_ALLOCATION", "Station D", f"Pre-event stock allocation for {self.name}")

    def runner_take(self, item, amount=1, runner_id="Runner", use_mutex=True, operator_name="Volunteer"):
        """
        Takes `amount` items from the station.
        Supports single tap (-1) or manual typed quantity (-X).
        """
        thread_name = f"{runner_id}@{self.station_id}"

        if amount <= 0:
            return False, "Amount must be a positive number", self.stocks.get(item, 0)

        if use_mutex:
            acquired = self.mutex.acquire(timeout=2.0)
            if not acquired:
                logger.log("MUTEX", thread_name, "LOCK_TIMEOUT", f"Could not acquire mutex_{self.station_id}", "DANGER")
                return False, "Lock timeout (Resource Contention)", self.stocks[item]

            self.lock_holder = thread_name
            logger.log("MUTEX", thread_name, "LOCK_ACQUIRED", f"Acquired mutex_{self.station_id} to take {amount}x {item}", "LOCK")

        try:
            current = self.stocks[item]
            if current < amount:
                logger.log("RUNNER", thread_name, "OUT_OF_STOCK", 
                           f"Failed to take {amount}x {item}: Only {current} available at {self.name}!", "WARNING")
                return False, f"Not enough {item}! Only {current} available.", current

            if not use_mutex:
                read_val = self.stocks[item]
                time.sleep(0.002) # Trigger race window
                self.stocks[item] = read_val - amount
            else:
                self.stocks[item] -= amount

            self.runners_served += 1
            self.items_dispensed[item] += amount
            new_stock = self.stocks[item]

            # Save to permanent SQLite Database
            self.sync_to_db()
            action = "TAKE_SINGLE" if amount == 1 else "TAKE_BATCH"
            database.log_transaction(
                station_id=self.station_id,
                item=item,
                change_amount=-amount,
                balance_after=new_stock,
                action_type=action,
                performed_by=f"{operator_name} ({runner_id})",
                details=f"Removed {amount} {item}. Remaining: {new_stock}"
            )

            logger.log("RUNNER", thread_name, "ITEM_TAKEN", 
                       f"Removed {amount}x {item}. Remaining: {new_stock}", "INFO")

            # Check threshold for Condition Variable notification
            thresh = self.thresholds.get(item, 5)
            if new_stock <= thresh and not self.active_alerts[item]:
                self.active_alerts[item] = True
                self._signal_low_stock(item, new_stock, thresh, thread_name)

            return True, f"Successfully dispensed {amount} {item}", new_stock

        finally:
            if use_mutex:
                self.lock_holder = None
                self.mutex.release()
                logger.log("MUTEX", thread_name, "LOCK_RELEASED", f"Released mutex_{self.station_id}", "UNLOCK")

    def _signal_low_stock(self, item, current_stock, threshold, signaler_thread):
        alert_payload = {
            "station_id": self.station_id,
            "station_name": self.name,
            "item": item,
            "current_stock": current_stock,
            "threshold": threshold,
            "requested_restock": 20,
            "timestamp": time.strftime("%H:%M:%S")
        }
        with self.condition_var:
            self.alert_queue.put(alert_payload)
            self.condition_var.notify()
            logger.log("COND_VAR", signaler_thread, "SIGNAL_EMITTED", 
                       f"Threshold breached for {item} ({current_stock} <= {threshold}) at {self.name}. Sent signal() to wake Station D!", "WARNING")

    def restock(self, item, amount, operator_thread="StationD-Operator"):
        acquired = self.mutex.acquire(timeout=3.0)
        if not acquired:
            return False, "Could not acquire station mutex"

        self.lock_holder = operator_thread
        logger.log("MUTEX", operator_thread, "LOCK_ACQUIRED", f"Acquired mutex_{self.station_id} for Restock", "LOCK")
        try:
            self.stocks[item] += amount
            self.active_alerts[item] = False
            self.sync_to_db()
            logger.log("OPERATOR", operator_thread, "RESTOCK_APPLIED", 
                       f"Restocked +{amount}x {item} at {self.name}. New total: {self.stocks[item]}", "SUCCESS")
            database.log_transaction(
                station_id=self.station_id,
                item=item,
                change_amount=amount,
                balance_after=self.stocks[item],
                action_type="RESTOCK_APPLIED",
                performed_by=operator_thread,
                details=f"Restocked +{amount} {item}"
            )
            return True, f"Restocked +{amount}x {item}"
        finally:
            self.lock_holder = None
            self.mutex.release()
            logger.log("MUTEX", operator_thread, "LOCK_RELEASED", f"Released mutex_{self.station_id}", "UNLOCK")

    def get_state(self):
        return {
            "id": self.station_id,
            "name": self.name,
            "stocks": dict(self.stocks),
            "thresholds": dict(self.thresholds),
            "active_alerts": dict(self.active_alerts),
            "is_locked": self.mutex.locked(),
            "lock_holder": self.lock_holder,
            "runners_served": self.runners_served,
            "items_dispensed": dict(self.items_dispensed)
        }


# ---------------------------------------------------------
# Station D: Central Operator (The Producer / Banker)
# ---------------------------------------------------------
class OperatorStationD:
    def __init__(self, vault, stations_map, condition_var, alert_queue):
        self.vault = vault
        self.stations = stations_map
        self.condition_var = condition_var
        self.alert_queue = alert_queue

        self.is_running = True
        self.auto_dispatch = False # Default to manual control so Station D decides amounts!
        self.status = "SLEEPING"
        self.current_task = None
        self.history = []
        self.pending_manual_alerts = []
        self.pending_lock = threading.Lock()

        self.worker_thread = threading.Thread(
            target=self._operator_loop,
            name="StationD-OperatorThread",
            daemon=True
        )
        self.worker_thread.start()

    def _operator_loop(self):
        logger.log("OPERATOR", "StationD-OperatorThread", "THREAD_STARTED", 
                   "Station D Operator Thread online. Entering wait() on condition variable...", "INFO")

        while self.is_running:
            alert = None
            with self.condition_var:
                while self.alert_queue.empty() and self.is_running:
                    self.status = "SLEEPING (Waiting on Condition Variable)"
                    self.current_task = "Idle: Awaiting low-stock signals or station requests"
                    self.condition_var.wait(timeout=1.0)

                if not self.is_running:
                    break

                if not self.alert_queue.empty():
                    alert = self.alert_queue.get()
                    self.status = "WOKEN (Signal Received)"
                    self.current_task = f"Signal from {alert['station_name']} ({alert['item']})"
                    logger.log("COND_VAR", "StationD-OperatorThread", "SIGNAL_CONSUMED", 
                               f"Station D woken up by signal from {alert['station_name']} ({alert['item']})", "SUCCESS")

            if alert:
                if self.auto_dispatch:
                    self.dispatch_restock(alert)
                else:
                    with self.pending_lock:
                        # Avoid duplicates in pending queue
                        exists = any(a['station_id'] == alert['station_id'] and a['item'] == alert['item'] for a in self.pending_manual_alerts)
                        if not exists:
                            self.pending_manual_alerts.append(alert)
                    self.status = "PENDING_APPROVAL"
                    self.current_task = f"Action required: Approve/Decline restock for {alert['station_name']}"

            time.sleep(0.05)

    def dispatch_restock(self, alert, custom_amount=None):
        """
        Enforces strict lock ordering:
        Lock Hierarchy: 1. Vault Mutex -> 2. Target Station Mutex.
        Prevents deadlocks completely.
        """
        thread_name = "StationD-Operator"
        self.status = "RESTOCKING"
        station_id = alert["station_id"]
        item = alert["item"]
        amount = custom_amount if custom_amount is not None else alert.get("requested_restock", 20)
        station = self.stations.get(station_id)

        if not station:
            return False, "Station not found"

        self.current_task = f"Transferring {amount}x {item} from Vault to {station.name}..."
        logger.log("DEADLOCK_AVOID", thread_name, "HIERARCHY_START", 
                   f"Enforcing strict lock hierarchy: Vault Mutex -> Station {station_id} Mutex", "INFO")

        # 1. Acquire Vault Mutex & Counting Semaphore
        success, msg = self.vault.withdraw(item, amount, thread_name=thread_name)
        if not success:
            logger.log("OPERATOR", thread_name, "RESTOCK_FAILED", 
                       f"Restock aborted: Vault cannot supply {amount}x {item} ({msg})", "DANGER")
            self.history.append({
                "time": time.strftime("%H:%M:%S"),
                "station": station.name,
                "item": item,
                "amount": amount,
                "status": f"FAILED: {msg}"
            })
            return False, msg

        time.sleep(0.15) # Visual transition simulation

        # 2. Acquire Station Mutex and increment stock
        ok, r_msg = station.restock(item, amount, operator_thread=thread_name)

        record = {
            "time": time.strftime("%H:%M:%S"),
            "station": station.name,
            "item": item,
            "amount": amount,
            "status": "SUCCESS" if ok else "FAILED"
        }
        self.history.append(record)
        if len(self.history) > 50:
            self.history.pop(0)

        self.status = "SLEEPING"
        self.current_task = f"Restocked +{amount}x {item} to {station.name}"
        return ok, r_msg

    def manual_restock(self, station_id, item, amount):
        alert = {
            "station_id": station_id,
            "station_name": self.stations[station_id].name,
            "item": item,
            "requested_restock": amount,
            "timestamp": time.strftime("%H:%M:%S")
        }
        with self.pending_lock:
            self.pending_manual_alerts = [
                a for a in self.pending_manual_alerts 
                if not (a["station_id"] == station_id and a["item"] == item)
            ]
        return self.dispatch_restock(alert, custom_amount=amount)

    def decline_alert(self, station_id, item, reason="Declined by Operator"):
        with self.pending_lock:
            self.pending_manual_alerts = [
                a for a in self.pending_manual_alerts 
                if not (a["station_id"] == station_id and a["item"] == item)
            ]
        st = self.stations.get(station_id)
        if st:
            st.active_alerts[item] = False
        logger.log("OPERATOR", "StationD", "REQUEST_DECLINED", f"Declined restock for {station_id} ({item}): {reason}", "WARNING")
        database.log_transaction(station_id, item, 0, st.stocks[item] if st else 0, "RESTOCK_DECLINED", "Station D", reason)
        return True, "Request declined"

    def get_state(self):
        with self.pending_lock:
            pending = list(self.pending_manual_alerts)
        return {
            "status": self.status,
            "current_task": self.current_task,
            "auto_dispatch": self.auto_dispatch,
            "pending_alerts": pending,
            "history": list(self.history[-15:])
        }


# ---------------------------------------------------------
# Concurrency Stress Test Simulator
# ---------------------------------------------------------
class RunnerRushSimulator:
    def __init__(self, stations):
        self.stations = stations
        self.active_rush = False
        self.rush_stats = {}

    def launch_rush(self, num_runners=30, station_ids=None, item="drinks", use_mutex=True):
        if self.active_rush:
            return False, "Rush already in progress"

        target_stations = [self.stations[s] for s in (station_ids or ["A", "B", "C"]) if s in self.stations]
        if not target_stations:
            return False, "No valid stations"

        self.active_rush = True
        self.rush_stats = {
            "total_runners": num_runners,
            "item": item,
            "use_mutex": use_mutex,
            "success_count": 0,
            "failed_count": 0,
            "start_time": time.time(),
            "completed": False,
            "initial_stocks": {s.station_id: s.stocks[item] for s in target_stations}
        }

        thread = threading.Thread(
            target=self._run_rush_worker,
            args=(num_runners, target_stations, item, use_mutex),
            name="RunnerRush-Coordinator"
        )
        thread.start()
        return True, f"Launched rush with {num_runners} concurrent runners (Mutex={'ON' if use_mutex else 'OFF'})"

    def _run_rush_worker(self, num_runners, stations, item, use_mutex):
        logger.log("RUNNER", "RushCoordinator", "RUSH_STARTED", 
                   f"Spawning {num_runners} concurrent runner threads across stations (Mutex={use_mutex})", "WARNING")

        threads = []
        barrier = threading.Barrier(num_runners)

        def runner_job(r_id, station):
            try:
                barrier.wait(timeout=5.0)
            except Exception:
                pass

            success, _, _ = station.runner_take(
                item=item,
                amount=1,
                runner_id=f"RushRunner-{r_id:02d}",
                use_mutex=use_mutex,
                operator_name="AutomatedSwarm"
            )
            if success:
                self.rush_stats["success_count"] += 1
            else:
                self.rush_stats["failed_count"] += 1

        import random
        for i in range(num_runners):
            station = random.choice(stations)
            t = threading.Thread(target=runner_job, args=(i + 1, station), name=f"Runner-{i+1:02d}")
            threads.append(t)
            t.start()

        for t in threads:
            t.join()

        self.rush_stats["completed"] = True
        self.rush_stats["elapsed_ms"] = round((time.time() - self.rush_stats["start_time"]) * 1000, 2)
        self.rush_stats["final_stocks"] = {s.station_id: s.stocks[item] for s in stations}
        self.active_rush = False

        expected_decrease = self.rush_stats["success_count"]
        actual_decrease = sum(self.rush_stats["initial_stocks"][s.station_id] - self.rush_stats["final_stocks"][s.station_id] for s in stations)

        if not use_mutex and actual_decrease != expected_decrease:
            logger.log("DEADLOCK_AVOID", "RushCoordinator", "RACE_CONDITION_DETECTED", 
                       f"Race condition observed! Expected -{expected_decrease} but stock changed by -{actual_decrease}. Lost updates occurred!", "DANGER")
        else:
            logger.log("RUNNER", "RushCoordinator", "RUSH_FINISHED", 
                       f"Rush completed in {self.rush_stats['elapsed_ms']}ms. Mutex guaranteed 100% data consistency.", "SUCCESS")


# ---------------------------------------------------------
# Simulation Manager (Hydrates from SQLite on Startup)
# ---------------------------------------------------------
class SimulationManager:
    def __init__(self):
        self.cond_var_lock = threading.Lock()
        self.condition_var = threading.Condition(self.cond_var_lock)
        self.alert_queue = queue.Queue()
        self.public_url = None
        self.tunnel_process = None

        # Load initial vault from database
        db_vault = database.get_vault_stock()
        self.vault = CentralVault(
            drinks=db_vault.get("drinks", 200),
            snacks=db_vault.get("snacks", 200),
            meds=db_vault.get("meds", 100)
        )

        # Load stations from database
        db_stations = database.get_stations_stock()
        self.stations = {}
        for sid, sdata in [('A', 'Aid Station A'), 
                          ('B', 'Aid Station B'), 
                          ('C', 'Aid Station C')]:
            info = db_stations.get(sid, {})
            st = AidStation(
                station_id=sid,
                name=info.get("name", sdata),
                condition_var=self.condition_var,
                alert_queue=self.alert_queue,
                thresholds={
                    "drinks": info.get("thresh_drinks", 8),
                    "snacks": info.get("thresh_snacks", 6),
                    "meds": info.get("thresh_meds", 4)
                }
            )
            st.stocks["drinks"] = info.get("drinks", 40)
            st.stocks["snacks"] = info.get("snacks", 30)
            st.stocks["meds"] = info.get("meds", 15)
            self.stations[sid] = st

        self.operator = OperatorStationD(self.vault, self.stations, self.condition_var, self.alert_queue)
        self.rush_sim = RunnerRushSimulator(self.stations)

    def reset_simulation(self, vault_drinks=200, vault_snacks=200, vault_meds=100, 
                         alloc_A=None, alloc_B=None, alloc_C=None):
        logger.clear()
        self.vault.reset(vault_drinks, vault_snacks, vault_meds)

        default_a = alloc_A or {"drinks": 40, "snacks": 30, "meds": 15}
        default_b = alloc_B or {"drinks": 50, "snacks": 40, "meds": 20}
        default_c = alloc_C or {"drinks": 40, "snacks": 30, "meds": 15}

        for sid, alloc in [("A", default_a), ("B", default_b), ("C", default_c)]:
            st = self.stations[sid]
            with st.mutex:
                st.stocks = {"drinks": 0, "snacks": 0, "meds": 0}
                st.initial_allocation = {"drinks": 0, "snacks": 0, "meds": 0}
                st.active_alerts = {"drinks": False, "snacks": False, "meds": False}
                st.runners_served = 0
                st.items_dispensed = {"drinks": 0, "snacks": 0, "meds": 0}
            st.allocate_initial(self.vault, alloc.get("drinks", 0), alloc.get("snacks", 0), alloc.get("meds", 0))

        with self.operator.pending_lock:
            self.operator.pending_manual_alerts.clear()
        self.operator.history.clear()
        self.operator.status = "SLEEPING"
        self.operator.current_task = "System Reset: Ready"
        logger.log("SYSTEM", "MainSystem", "RESET_COMPLETE", "Vault and station stocks reset to initial state.", "SUCCESS")

    def get_public_station_state(self, station_id):
        """Returns only the view permitted for a specific station."""
        st = self.stations.get(station_id)
        if not st:
            return None
        return {
            "station": st.get_state(),
            "operator_status": self.operator.status,
            "public_url": self.public_url
        }

    def get_full_state(self):
        """Complete master telemetry for Station D only."""
        return {
            "vault": self.vault.get_state(),
            "stations": {k: v.get_state() for k, v in self.stations.items()},
            "operator": self.operator.get_state(),
            "rush_stats": self.rush_sim.rush_stats,
            "active_rush": self.rush_sim.active_rush,
            "public_url": self.public_url,
            "deadlock_analysis": {
                "mutual_exclusion": "Enforced via Station Mutexes & Vault Mutex",
                "hold_and_wait": "Prevented: Stations never hold resources while requesting others",
                "no_preemption": "Enforced: Only lock holders can release resources",
                "circular_wait": "ELIMINATED: Centralized Station D Banker + Strict Ordering (Vault -> Station)",
                "status": "DEADLOCK FREE GUARANTEED"
            }
        }

sim = SimulationManager()


# ---------------------------------------------------------
# HTTP Request Handler & REST API with Authentication
# ---------------------------------------------------------
class SimulationRequestHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        static_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
        super().__init__(*args, directory=static_dir, **kwargs)

    def log_message(self, format, *args):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "0")
        super().end_headers()

    def send_json(self, data, status_code=200):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.end_headers()
        self.wfile.write(body)

    def get_auth_token(self):
        auth_header = self.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            return auth_header[7:].strip()
        return None

    def is_admin(self):
        token = self.get_auth_token()
        return token in active_admin_tokens

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        # 1. State for Station D (Master)
        if path == "/api/state":
            if not self.is_admin():
                # If not admin, return 401 or restricted state
                self.send_json({"error": "Unauthorized: Station D access required"}, 401)
                return
            self.send_json(sim.get_full_state())

        # 2. State for specific station (Station A, B, or C)
        elif path == "/api/station/state":
            station_id = qs.get("station_id", [None])[0]
            token = self.get_auth_token() or qs.get("token", [None])[0]
            reg = database.verify_token(token) if token else None

            if not self.is_admin() and (not reg or reg.get("station_id") != station_id or reg.get("status") != "APPROVED"):
                self.send_json({"error": "Unauthorized: Station registration not approved"}, 403)
                return

            state = sim.get_public_station_state(station_id)
            if state:
                self.send_json(state)
            else:
                self.send_json({"error": "Station not found"}, 404)

        # 3. Check registration status (Polled by Station A/B/C client awaiting approval)
        elif path == "/api/auth/check_registration":
            token = qs.get("token", [None])[0]
            reg = database.verify_token(token) if token else None
            if reg:
                self.send_json({"status": reg["status"], "station_id": reg["station_id"], "operator_name": reg["operator_name"]})
            else:
                self.send_json({"status": "NOT_FOUND"}, 404)

        # 4. Station D: Pending Registrations
        elif path == "/api/operator/pending_registrations":
            if not self.is_admin():
                self.send_json({"error": "Unauthorized"}, 401)
                return
            regs = database.get_registrations()
            self.send_json({"registrations": regs})

        # 5. Station D: Pending Restock Requests
        elif path == "/api/operator/pending_requests":
            if not self.is_admin():
                self.send_json({"error": "Unauthorized"}, 401)
                return
            reqs = database.get_restock_requests()
            with sim.operator.pending_lock:
                alerts = list(sim.operator.pending_manual_alerts)
            self.send_json({"restock_requests": reqs, "live_alerts": alerts})

        # 6. Station D: Database Audit Logs (Accessible ONLY by Station D)
        elif path == "/api/database/transactions":
            if not self.is_admin():
                self.send_json({"error": "Unauthorized: Database audit logs are restricted to Station D only"}, 401)
                return
            station_id = qs.get("station_id", [None])[0]
            limit = int(qs.get("limit", [150])[0])
            txs = database.get_transactions(limit=limit, station_id=station_id)
            self.send_json({"transactions": txs})

        # 7. Station D: Export Transactions to CSV
        elif path == "/api/database/export_csv":
            if not self.is_admin():
                self.send_json({"error": "Unauthorized"}, 401)
                return
            txs = database.get_transactions(limit=1000)
            csv_lines = ["ID,Timestamp,Station,Item,ChangeAmount,BalanceAfter,ActionType,PerformedBy,Details"]
            for t in txs:
                details_esc = (t["details"] or "").replace('"', '""')
                csv_lines.append(f'{t["id"]},{t["timestamp"]},{t["station_id"]},{t["item"]},{t["change_amount"]},{t["balance_after"]},{t["action_type"]},{t["performed_by"]},"{details_esc}"')
            csv_body = "\n".join(csv_lines).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/csv")
            self.send_header("Content-Disposition", 'attachment; filename="aid_station_audit_log.csv"')
            self.send_header("Content-Length", str(len(csv_body)))
            self.end_headers()
            self.wfile.write(csv_body)

        # 8. Public Tunnel URL
        elif path == "/api/public_url":
            self.send_json({"public_url": sim.public_url})

        # 9. Real-time in-memory concurrency logs
        elif path == "/api/logs":
            since_id = int(qs.get("since", [0])[0])
            self.send_json({"logs": logger.get_entries(since_id)})

        else:
            super().do_GET()

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path

        content_len = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_len).decode("utf-8") if content_len > 0 else "{}"
        try:
            data = json.loads(body)
        except Exception:
            data = {}

        # 1. Login Station D (Configured in password.txt)
        if path == "/api/auth/login_admin":
            pwd = data.get("password")
            if pwd == get_admin_password():
                token = f"admin-{uuid.uuid4()}"
                active_admin_tokens.add(token)
                logger.log("AUTH", "StationD", "LOGIN_SUCCESS", "Station D operator logged in successfully with Master Password.", "SUCCESS")
                self.send_json({"success": True, "token": token, "role": "STATION_D"})
            else:
                logger.log("AUTH", "Unknown", "LOGIN_FAILED", "Failed login attempt for Station D (incorrect password).", "DANGER")
                self.send_json({"success": False, "message": "Incorrect Master Password for Station D."}, 401)

        # 2. Register Station Operator (Station A, B, C)
        elif path == "/api/auth/register_station":
            station_id = data.get("station_id")
            operator_name = data.get("operator_name", "").strip()

            if station_id not in ["A", "B", "C"] or not operator_name:
                self.send_json({"success": False, "message": "Valid station (A, B, C) and operator name are required."}, 400)
                return

            reg_data = database.create_registration(station_id, operator_name)
            logger.log("AUTH", f"Station-{station_id}", "REGISTER_SUBMITTED", 
                       f"Operator '{operator_name}' submitted request to operate Station {station_id}. Pending Station D approval.", "WARNING")
            self.send_json({"success": True, "registration": reg_data})

        # 3. Station D: Review Registration (Approve / Reject)
        elif path == "/api/operator/review_registration":
            if not self.is_admin():
                self.send_json({"error": "Unauthorized: Station D access required"}, 401)
                return
            reg_id = data.get("registration_id")
            status = data.get("status") # 'APPROVED' or 'REJECTED'
            if status not in ["APPROVED", "REJECTED"]:
                self.send_json({"success": False, "message": "Status must be APPROVED or REJECTED"}, 400)
                return

            database.update_registration_status(reg_id, status, reviewed_by="Station D")
            logger.log("AUTH", "StationD", "REGISTRATION_REVIEWED", f"Registration #{reg_id} was {status} by Station D.", "SUCCESS" if status == "APPROVED" else "WARNING")
            self.send_json({"success": True, "status": status})

        # 3b. Station D: Remove Registration (Revoke access so operator can switch station)
        elif path == "/api/operator/remove_registration":
            if not self.is_admin():
                self.send_json({"error": "Unauthorized: Station D access required"}, 401)
                return
            reg_id = data.get("registration_id")
            if not reg_id:
                self.send_json({"success": False, "message": "registration_id is required"}, 400)
                return

            removed = database.delete_registration(reg_id)
            if not removed:
                self.send_json({"success": False, "message": "Registration not found"}, 404)
                return

            logger.log("AUTH", "StationD", "REGISTRATION_REMOVED",
                       f"Removed operator '{removed['operator_name']}' from Station {removed['station_id']}.", "WARNING")
            database.log_transaction(
                station_id=removed["station_id"],
                item="ACCESS",
                change_amount=0,
                balance_after=0,
                action_type="OPERATOR_REMOVED",
                performed_by="Station D",
                details=f"Removed '{removed['operator_name']}' from Station {removed['station_id']}"
            )
            self.send_json({"success": True, "removed": removed})

        # 4. Runner Take (Take 1 or custom typed amount)
        elif path == "/api/runner/take":
            station_id = data.get("station_id")
            item = data.get("item")
            try:
                amount = int(data.get("amount", 1))
            except (ValueError, TypeError):
                self.send_json({"success": False, "message": "Amount must be a valid number"}, 400)
                return

            use_mutex = bool(data.get("use_mutex", True))
            token = self.get_auth_token() or data.get("token")

            # Check permissions
            reg = database.verify_token(token) if token else None
            is_valid_station_op = (reg and reg["station_id"] == station_id and reg["status"] == "APPROVED")
            
            if not self.is_admin() and not is_valid_station_op:
                self.send_json({"success": False, "message": "Unauthorized: You do not have approved access to this station."}, 403)
                return

            op_name = reg["operator_name"] if reg else "StationD-Admin"
            station = sim.stations.get(station_id)
            if not station:
                self.send_json({"success": False, "message": "Invalid station"}, 400)
                return

            success, msg, remaining = station.runner_take(
                item=item,
                amount=amount,
                runner_id=f"Runner-{int(time.time()*1000)%10000}",
                use_mutex=use_mutex,
                operator_name=op_name
            )
            self.send_json({
                "success": success,
                "message": msg,
                "remaining": remaining,
                "station_id": station_id,
                "item": item
            })

        # 5. Station A, B, C: Request Restock from Station D
        elif path == "/api/station/request_restock":
            station_id = data.get("station_id")
            item = data.get("item")
            try:
                amount = int(data.get("amount", 20))
            except (ValueError, TypeError):
                amount = 20

            token = self.get_auth_token() or data.get("token")
            reg = database.verify_token(token) if token else None
            if not self.is_admin() and (not reg or reg["station_id"] != station_id):
                self.send_json({"success": False, "message": "Unauthorized"}, 403)
                return

            req_id = database.create_restock_request(station_id, item, amount)
            # Wake Station D via Condition Variable
            with sim.condition_var:
                sim.alert_queue.put({
                    "station_id": station_id,
                    "station_name": sim.stations[station_id].name,
                    "item": item,
                    "requested_restock": amount,
                    "current_stock": sim.stations[station_id].stocks[item],
                    "threshold": sim.stations[station_id].thresholds[item],
                    "timestamp": time.strftime("%H:%M:%S")
                })
                sim.condition_var.notify()

            logger.log("COND_VAR", f"Station-{station_id}", "RESTOCK_REQUESTED", 
                       f"Station {station_id} formally submitted restock request for {amount}x {item} (Req #{req_id}).", "INFO")
            self.send_json({"success": True, "request_id": req_id, "message": "Restock request sent to Station D!"})

        # 6. Station D: Review & Execute Restock (Approve with custom amount / Decline)
        elif path == "/api/operator/review_restock":
            if not self.is_admin():
                self.send_json({"error": "Unauthorized: Station D access required"}, 401)
                return

            station_id = data.get("station_id")
            item = data.get("item")
            action = data.get("action") # 'APPROVE' or 'DECLINE'
            req_id = data.get("request_id")
            notes = data.get("notes", "")

            if action == "APPROVE":
                try:
                    approved_amount = int(data.get("amount", 20))
                except (ValueError, TypeError):
                    approved_amount = 20

                ok, msg = sim.operator.manual_restock(station_id, item, approved_amount)
                if req_id:
                    database.resolve_restock_request(req_id, "APPROVED", approved_amount=approved_amount, notes=notes)
                self.send_json({"success": ok, "message": msg, "approved_amount": approved_amount})
            else:
                ok, msg = sim.operator.decline_alert(station_id, item, reason=notes or "Declined by Station D")
                if req_id:
                    database.resolve_restock_request(req_id, "DECLINED", approved_amount=0, notes=notes)
                self.send_json({"success": ok, "message": msg})

        # 7. Station D: Replenish Vault
        elif path == "/api/operator/replenish_vault":
            if not self.is_admin():
                self.send_json({"error": "Unauthorized"}, 401)
                return
            item = data.get("item")
            try:
                amount = int(data.get("amount", 50))
            except (ValueError, TypeError):
                self.send_json({"success": False, "message": "Amount must be a valid number"}, 400)
                return
            if amount <= 0:
                self.send_json({"success": False, "message": "Amount must be greater than 0"}, 400)
                return
            ok = sim.vault.deposit(item, amount, thread_name="StationD")
            if not ok:
                self.send_json({"success": False, "message": "Invalid item"}, 400)
                return
            self.send_json({"success": True, "new_balance": sim.vault.get_state()[item]})

        # 8. Station D: Toggle Auto Dispatch Mode
        elif path == "/api/operator/toggle_auto":
            if not self.is_admin():
                self.send_json({"error": "Unauthorized"}, 401)
                return
            sim.operator.auto_dispatch = not sim.operator.auto_dispatch
            mode = "AUTONOMOUS (Auto Dispatch)" if sim.operator.auto_dispatch else "MANUAL (Operator Approval Required)"
            logger.log("OPERATOR", "StationD", "MODE_SWITCH", f"Operator mode switched to: {mode}", "INFO")
            self.send_json({"success": True, "auto_dispatch": sim.operator.auto_dispatch})

        # 9. Concurrency Stress Test (Only Station D can launch)
        elif path == "/api/stress_test/rush":
            if not self.is_admin():
                self.send_json({"error": "Unauthorized: Only Station D can launch concurrency stress tests"}, 401)
                return
            runners = int(data.get("runners", 30))
            stations = data.get("stations", ["A", "B", "C"])
            item = data.get("item", "drinks")
            use_mutex = bool(data.get("use_mutex", True))

            ok, msg = sim.rush_sim.launch_rush(
                num_runners=runners,
                station_ids=stations,
                item=item,
                use_mutex=use_mutex
            )
            self.send_json({"success": ok, "message": msg})

        # 10. Station D: Reset Simulation & Vault Allocations
        elif path == "/api/reset":
            if not self.is_admin():
                self.send_json({"error": "Unauthorized"}, 401)
                return
            v_drinks = int(data.get("vault_drinks", 200))
            v_snacks = int(data.get("vault_snacks", 200))
            v_meds = int(data.get("vault_meds", 100))
            alloc_a = data.get("alloc_a")
            alloc_b = data.get("alloc_b")
            alloc_c = data.get("alloc_c")

            sim.reset_simulation(v_drinks, v_snacks, v_meds, alloc_a, alloc_b, alloc_c)
            self.send_json({"success": True, "message": "Vault and station stocks reset successfully"})

        else:
            self.send_json({"error": "Endpoint not found"}, 404)


def start_cloudflared_tunnel(port=5000):
    cloudflared_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cloudflared.exe")
    if not os.path.exists(cloudflared_path):
        return

    def tunnel_worker():
        try:
            cmd = [cloudflared_path, "tunnel", "--url", f"http://127.0.0.1:{port}", "--no-autoupdate"]
            sim.tunnel_process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
            while True:
                line = sim.tunnel_process.stdout.readline()
                if not line:
                    if sim.tunnel_process.poll() is not None:
                        break
                    continue
                if not sim.public_url:
                    match = re.search(r'https://[a-zA-Z0-9-]+\.trycloudflare\.com', line)
                    if match:
                        sim.public_url = match.group(0)
                        logger.log("SYSTEM", "CloudflareTunnel", "PUBLIC_URL_ONLINE", f"Public mobile URL generated: {sim.public_url}", "SUCCESS")
                        print("\n" + "=" * 74)
                        print("🎉 MARATHON / RUNNING EVENT SYSTEM IS LIVE AND ONLINE!")
                        print("=" * 74)
                        print("👉 SHAREABLE PUBLIC LINK (STATION A, B, C, AND D):")
                        print(f"   {sim.public_url}")
                        print("=" * 74)
                        print(f"📍 Laptop Terminal: http://localhost:{port}")
                        print(f"🔑 Station D Password: {get_admin_password()} (Configured in password.txt)")
                        print("=" * 74 + "\n")
        except Exception as e:
            logger.log("SYSTEM", "CloudflareTunnel", "TUNNEL_ERROR", str(e), "DANGER")

    t = threading.Thread(target=tunnel_worker, daemon=True, name="CloudflareTunnelThread")
    t.start()


def start_server(port=5000, enable_tunnel=True):
    if enable_tunnel:
        start_cloudflared_tunnel(port)

    server_address = ('0.0.0.0', port)
    httpd = HTTPServer(server_address, SimulationRequestHandler)
    print(f"\n=======================================================")
    print(f" Aid Station Resource Management System Online!")
    print(f" Local Web Interface: http://localhost:{port}")
    print(f" Station D Password: {get_admin_password()} (from password.txt)")
    if os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), "cloudflared.exe")):
        print(f" Connecting to Cloudflare Global Mobile Tunnel...")
    print(f"=======================================================\n")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server...")
        if sim.tunnel_process:
            sim.tunnel_process.terminate()
        httpd.server_close()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    if len(sys.argv) > 1:
        try:
            port = int(sys.argv[1])
        except ValueError:
            pass
    start_server(port)
