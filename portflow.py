#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# ======================================================================
# PROJECT: PortFlow
# AUTHOR:  @AmirMff
# LICENSE: MIT
# DESCRIPTION: Interactive Port Traffic Monitor & Auto-Susponder (Ubuntu)
# ======================================================================

import os
import sys
import re
import time
import sqlite3
import subprocess
from datetime import datetime, timedelta

# Configuration
VERSION = "1.2.0"
DB_DIR = "/opt/portflow"
DB_PATH = os.path.join(DB_DIR, "portflow.db")
SERVICE_NAME = "portflow"
GITHUB_REPO = "AmirMff/PortFlow"

# Fallback to local directory if not writable (for local testing/non-root)
if not os.access(os.path.dirname(DB_PATH) if os.path.exists(DB_PATH) else ".", os.W_OK):
    DB_DIR = os.getcwd()
    DB_PATH = os.path.join(DB_DIR, "portflow.db")

# CLI Colors - btop inspired vibrant theme
class Colors:
    HEADER = '\033[95m'
    CYAN = '\033[96m'
    BLUE = '\033[94m'
    GREEN = '\033[92m'
    WARNING = '\033[93m'
    FAIL = '\033[91m'
    ENDC = '\033[0m'
    BOLD = '\033[1m'
    UNDERLINE = '\033[4m'
    GRAY = '\033[90m'
    WHITE = '\033[97m'
    
    # Custom colored status
    STATUS_ACTIVE = '\033[92m● Active\033[0m'
    STATUS_BLOCKED = '\033[91m■ Blocked\033[0m'

# Sparkline characters
SPARK_CHARS = [" ", " ", "▂", "▃", "▄", "▅", "▆", "▇", "█"]

def get_sparkline(values, width=15):
    """Generates an ASCII sparkline graph of a list of numeric values, padded to width."""
    vals = list(values)
    if len(vals) < width:
        vals = [0] * (width - len(vals)) + vals
    
    max_val = max(vals) if vals else 1
    if max_val == 0:
        max_val = 1
        
    spark = []
    for v in vals:
        idx = int(round((len(SPARK_CHARS) - 1) * (v / max_val)))
        idx = max(0, min(idx, len(SPARK_CHARS) - 1))
        spark.append(SPARK_CHARS[idx])
    return "".join(spark)

# Utility Functions
def is_linux():
    return sys.platform.startswith("linux")

def run_command(cmd):
    """Executes a shell command and returns stdout, stderr, and exit code."""
    try:
        res = subprocess.run(cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        return res.stdout, res.stderr, res.returncode
    except Exception as e:
        return "", str(e), -1

def format_bytes(b):
    """Formats bytes to human readable format (B, KB, MB, GB, TB)."""
    if b is None or b < 0:
        b = 0
    for unit in ['B', 'KB', 'MB', 'GB', 'TB', 'PB']:
        if b < 1024.0:
            return f"{b:.2f} {unit}"
        b /= 1024.0
    return f"{b:.2f} EB"

def parse_bytes_input(val_str):
    """Parses user input string like '10G', '500M' into bytes."""
    val_str = val_str.strip().upper()
    if not val_str:
        return 0
    match = re.match(r'^(\d+(?:\.\d+)?)\s*(B|KB|MB|GB|TB|K|M|G|T)?$', val_str)
    if not match:
        raise ValueError("Invalid format. Use numbers optionally followed by K, M, G, T (e.g. 50G, 500M).")
    
    val = float(match.group(1))
    unit = match.group(2)
    
    if unit in ['KB', 'K']:
        val *= 1024
    elif unit in ['MB', 'M']:
        val *= 1024 * 1024
    elif unit in ['GB', 'G']:
        val *= 1024 * 1024 * 1024
    elif unit in ['TB', 'T']:
        val *= 1024 * 1024 * 1024 * 1024
        
    return int(val)

def draw_progress_bar(used, limit, width=15):
    """Draws a beautiful block-style progress bar for limit usage."""
    if not limit or limit <= 0:
        return f"{Colors.GREEN}Unlimited{Colors.ENDC}"
    pct = used / limit
    filled_len = int(round(width * min(pct, 1.0)))
    bar = '█' * filled_len + '░' * (width - filled_len)
    
    if pct >= 0.9:
        color = Colors.FAIL
    elif pct >= 0.70:
        color = Colors.WARNING
    else:
        color = Colors.GREEN
        
    return f"{color}{bar} {pct*100:.1f}%{Colors.ENDC}"

def draw_panel(title, content_lines, width=84, color=Colors.CYAN):
    """Draws a beautiful unicode border panel with padded contents."""
    border_top = f"{color}╔═ {Colors.BOLD}{Colors.WHITE}{title}{Colors.ENDC}{color} {'═' * (width - 6 - len(title))}╗{Colors.ENDC}"
    border_bottom = f"{color}╚{'═' * (width - 2)}╝{Colors.ENDC}"
    
    lines = [border_top]
    for line in content_lines:
        raw_len = len(re.sub(r'\033\[[0-9;]*[a-zA-Z]', '', line))
        padding = " " * max(0, width - 4 - raw_len)
        lines.append(f"{color}║{Colors.ENDC} {line}{padding} {color}║{Colors.ENDC}")
    lines.append(border_bottom)
    return "\n".join(lines)

def get_system_network_traffic():
    """Parses /proc/net/dev to get total system RX and TX bytes."""
    rx_bytes = 0
    tx_bytes = 0
    if not is_linux():
        return 0, 0
    try:
        with open("/proc/net/dev", "r") as f:
            lines = f.readlines()
        for line in lines[2:]:
            parts = line.split()
            if len(parts) >= 17:
                interface = parts[0].strip(":")
                if interface.startswith("lo") or interface.startswith("docker") or interface.startswith("veth"):
                    continue
                rx_bytes += int(parts[1])
                tx_bytes += int(parts[9])
    except Exception:
        pass
    return rx_bytes, tx_bytes


# Database management class
class Database:
    def __init__(self, db_path):
        self.db_path = db_path
        self.init_db()

    def get_conn(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def init_db(self):
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        with self.get_conn() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS ports (
                    port INTEGER PRIMARY KEY,
                    label TEXT NOT NULL,
                    traffic_limit INTEGER DEFAULT 0,
                    total_used INTEGER DEFAULT 0,
                    status TEXT DEFAULT 'active',
                    last_reset TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS traffic_history (
                    port INTEGER,
                    timestamp TEXT,
                    bytes_in INTEGER DEFAULT 0,
                    bytes_out INTEGER DEFAULT 0,
                    PRIMARY KEY (port, timestamp),
                    FOREIGN KEY (port) REFERENCES ports(port) ON DELETE CASCADE
                )
            """)
            conn.commit()

    def add_port(self, port, label, limit):
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self.get_conn() as conn:
            conn.execute("""
                INSERT INTO ports (port, label, traffic_limit, total_used, status, last_reset, created_at)
                VALUES (?, ?, ?, 0, 'active', ?, ?)
            """, (port, label, limit, now, now))
            conn.commit()

    def update_port(self, port, label, limit):
        with self.get_conn() as conn:
            conn.execute("""
                UPDATE ports
                SET label = ?, traffic_limit = ?
                WHERE port = ?
            """, (label, limit, port))
            conn.commit()

    def delete_port(self, port):
        with self.get_conn() as conn:
            conn.execute("DELETE FROM ports WHERE port = ?", (port,))
            conn.execute("DELETE FROM traffic_history WHERE port = ?", (port,))
            conn.commit()

    def reset_port_counter(self, port):
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self.get_conn() as conn:
            conn.execute("""
                UPDATE ports
                SET total_used = 0, status = 'active', last_reset = ?
                WHERE port = ?
            """, (now, port))
            conn.commit()

    def set_port_status(self, port, status):
        with self.get_conn() as conn:
            conn.execute("UPDATE ports SET status = ? WHERE port = ?", (status, port))
            conn.commit()

    def add_traffic(self, port, bytes_in, bytes_out):
        now_hour = datetime.now().strftime("%Y-%m-%d %H:00:00")
        with self.get_conn() as conn:
            conn.execute("""
                INSERT INTO traffic_history (port, timestamp, bytes_in, bytes_out)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(port, timestamp) DO UPDATE SET
                    bytes_in = bytes_in + excluded.bytes_in,
                    bytes_out = bytes_out + excluded.bytes_out
            """, (port, now_hour, bytes_in, bytes_out))
            
            conn.execute("""
                UPDATE ports
                SET total_used = total_used + ?
                WHERE port = ?
            """, (bytes_in + bytes_out, port))
            conn.commit()

    def get_ports(self):
        with self.get_conn() as conn:
            cursor = conn.execute("SELECT * FROM ports ORDER BY port ASC")
            return [dict(row) for row in cursor.fetchall()]

    def get_port(self, port):
        with self.get_conn() as conn:
            cursor = conn.execute("SELECT * FROM ports WHERE port = ?", (port,))
            row = cursor.fetchone()
            return dict(row) if row else None

    def get_port_summary(self, port):
        now = datetime.now()
        today_str = now.strftime("%Y-%m-%d")
        yesterday_str = (now - timedelta(days=1)).strftime("%Y-%m-%d")
        this_month_str = now.strftime("%Y-%m")
        
        first_of_this_month = now.replace(day=1)
        last_month_val = first_of_this_month - timedelta(days=1)
        last_month_str = last_month_val.strftime("%Y-%m")
        
        summary = {
            "today": {"in": 0, "out": 0},
            "yesterday": {"in": 0, "out": 0},
            "this_month": {"in": 0, "out": 0},
            "last_month": {"in": 0, "out": 0},
            "all_time": {"in": 0, "out": 0}
        }
        
        with self.get_conn() as conn:
            cursor = conn.execute("""
                SELECT timestamp, bytes_in, bytes_out 
                FROM traffic_history 
                WHERE port = ?
            """, (port,))
            rows = cursor.fetchall()
            
            for row in rows:
                ts = row["timestamp"]
                b_in = row["bytes_in"]
                b_out = row["bytes_out"]
                
                summary["all_time"]["in"] += b_in
                summary["all_time"]["out"] += b_out
                
                if ts.startswith(today_str):
                    summary["today"]["in"] += b_in
                    summary["today"]["out"] += b_out
                elif ts.startswith(yesterday_str):
                    summary["yesterday"]["in"] += b_in
                    summary["yesterday"]["out"] += b_out
                
                if ts.startswith(this_month_str):
                    summary["this_month"]["in"] += b_in
                    summary["this_month"]["out"] += b_out
                elif ts.startswith(last_month_str):
                    summary["last_month"]["in"] += b_in
                    summary["last_month"]["out"] += b_out
                    
        return summary

    def get_daily_history(self, port, days=30):
        with self.get_conn() as conn:
            cursor = conn.execute("""
                SELECT substr(timestamp, 1, 10) as date_only, 
                       SUM(bytes_in) as total_in, 
                       SUM(bytes_out) as total_out
                FROM traffic_history
                WHERE port = ?
                GROUP BY date_only
                ORDER BY date_only DESC
                LIMIT ?
            """, (port, days))
            rows = cursor.fetchall()
            return [(r["date_only"], r["total_in"], r["total_out"]) for r in reversed(rows)]

    def get_monthly_history(self, port):
        with self.get_conn() as conn:
            cursor = conn.execute("""
                SELECT substr(timestamp, 1, 7) as month_only, 
                       SUM(bytes_in) as total_in, 
                       SUM(bytes_out) as total_out
                FROM traffic_history
                WHERE port = ?
                GROUP BY month_only
                ORDER BY month_only DESC
                LIMIT 12
            """, (port,))
            rows = cursor.fetchall()
            return [(r["month_only"], r["total_in"], r["total_out"]) for r in reversed(rows)]


# iptables rules manager helpers
def get_iptables_monitored_ports(chain):
    ports = set()
    if not is_linux():
        return ports
    stdout, _, _ = run_command(f"iptables -t mangle -L {chain} -v -n -x")
    pattern = r'(dpt|spt):(\d+)'
    for line in stdout.splitlines():
        match = re.search(pattern, line)
        if match:
            ports.add(int(match.group(2)))
    return ports

def sync_monitoring_rules(db_ports):
    if not is_linux():
        return
    current_in_ports = get_iptables_monitored_ports("MONITOR_IN")
    current_out_ports = get_iptables_monitored_ports("MONITOR_OUT")
    
    for port in db_ports:
        if port not in current_in_ports:
            run_command(f"iptables -t mangle -A MONITOR_IN -p tcp --dport {port}")
            run_command(f"iptables -t mangle -A MONITOR_IN -p udp --dport {port}")
        if port not in current_out_ports:
            run_command(f"iptables -t mangle -A MONITOR_OUT -p tcp --sport {port}")
            run_command(f"iptables -t mangle -A MONITOR_OUT -p udp --sport {port}")
            
    for port in current_in_ports:
        if port not in db_ports:
            run_command(f"iptables -t mangle -D MONITOR_IN -p tcp --dport {port}")
            run_command(f"iptables -t mangle -D MONITOR_IN -p udp --dport {port}")
            
    for port in current_out_ports:
        if port not in db_ports:
            run_command(f"iptables -t mangle -D MONITOR_OUT -p tcp --sport {port}")
            run_command(f"iptables -t mangle -D MONITOR_OUT -p udp --sport {port}")

def sync_blocking_rules(blocked_ports):
    if not is_linux():
        return
    run_command("iptables -F MONITOR_BLOCK")
    for port in blocked_ports:
        run_command(f"iptables -A MONITOR_BLOCK -p tcp --dport {port} -j DROP")
        run_command(f"iptables -A MONITOR_BLOCK -p tcp --sport {port} -j DROP")
        run_command(f"iptables -A MONITOR_BLOCK -p udp --dport {port} -j DROP")
        run_command(f"iptables -A MONITOR_BLOCK -p udp --sport {port} -j DROP")


# Background Daemon Execution
class TrafficMonitorDaemon:
    def __init__(self, db):
        self.db = db
        self.last_counters = {}
        self.last_sync_time = 0

    def setup_iptables(self):
        if not is_linux():
            print("Running in simulated mode (non-Linux environment).")
            return
        
        # Mangle Table setup (for traffic counting)
        run_command("iptables -t mangle -N MONITOR_IN 2>/dev/null")
        run_command("iptables -t mangle -N MONITOR_OUT 2>/dev/null")
        run_command("iptables -t mangle -C PREROUTING -j MONITOR_IN 2>/dev/null || iptables -t mangle -I PREROUTING -j MONITOR_IN")
        run_command("iptables -t mangle -C POSTROUTING -j MONITOR_OUT 2>/dev/null || iptables -t mangle -I POSTROUTING -j MONITOR_OUT")
        
        # Filter Table setup (for automatic limit blocking)
        run_command("iptables -N MONITOR_BLOCK 2>/dev/null")
        run_command("iptables -C INPUT -j MONITOR_BLOCK 2>/dev/null || iptables -I INPUT -j MONITOR_BLOCK")
        run_command("iptables -C FORWARD -j MONITOR_BLOCK 2>/dev/null || iptables -I FORWARD -j MONITOR_BLOCK")
        
        # Clean sync on startup
        ports = self.db.get_ports()
        port_ids = [p["port"] for p in ports]
        blocked_ports = [p["port"] for p in ports if p["status"] == 'blocked']
        sync_monitoring_rules(port_ids)
        sync_blocking_rules(blocked_ports)
        print("Iptables structures initialized and synchronized.")

    def read_counters(self):
        counters = {}
        if not is_linux():
            # Mock data generation for non-linux systems
            ports = [p["port"] for p in self.db.get_ports()]
            if not hasattr(self, "_sim_counters"):
                self._sim_counters = {p: {"in": 5000000, "out": 2000000} for p in ports}
            import random
            for p in ports:
                p_status = self.db.get_port(p)
                if p_status and p_status["status"] == 'active':
                    self._sim_counters[p]["in"] += random.randint(10000, 500000)
                    self._sim_counters[p]["out"] += random.randint(5000, 250000)
                counters[p] = {
                    "in": self._sim_counters[p]["in"],
                    "out": self._sim_counters[p]["out"]
                }
            return counters

        # Linux iptables parse
        stdout_in, _, _ = run_command("iptables -t mangle -L MONITOR_IN -v -n -x")
        stdout_out, _, _ = run_command("iptables -t mangle -L MONITOR_OUT -v -n -x")
        
        in_data = {}
        for line in stdout_in.splitlines():
            parts = line.split()
            if len(parts) >= 2:
                match = re.search(r'dpt:(\d+)', line)
                if match:
                    port = int(match.group(1))
                    try:
                        bytes_cnt = int(parts[1])
                        in_data[port] = in_data.get(port, 0) + bytes_cnt
                    except ValueError:
                        pass
                        
        out_data = {}
        for line in stdout_out.splitlines():
            parts = line.split()
            if len(parts) >= 2:
                match = re.search(r'spt:(\d+)', line)
                if match:
                    port = int(match.group(1))
                    try:
                        bytes_cnt = int(parts[1])
                        out_data[port] = out_data.get(port, 0) + bytes_cnt
                    except ValueError:
                        pass
                        
        all_ports = set(in_data.keys()).union(out_data.keys())
        for port in all_ports:
            counters[port] = {
                "in": in_data.get(port, 0),
                "out": out_data.get(port, 0)
            }
        return counters

    def run(self):
        self.setup_iptables()
        print(f"[{datetime.now()}] Daemon started. Monitoring traffic every 10 seconds...")
        
        while True:
            try:
                self.run_once()
            except Exception as e:
                print(f"[{datetime.now()}] Error in daemon iteration: {e}", file=sys.stderr)
            time.sleep(10)

    def run_once(self):
        ports = self.db.get_ports()
        port_ids = [p["port"] for p in ports]
        
        # Periodic iptables syncing (every 60 seconds)
        now_sec = time.time()
        if now_sec - self.last_sync_time > 60:
            if is_linux():
                sync_monitoring_rules(port_ids)
                blocked_ports = [p["port"] for p in ports if p["status"] == 'blocked']
                sync_blocking_rules(blocked_ports)
            self.last_sync_time = now_sec
            
        current_counters = self.read_counters()
        blocked_list_changed = False
        
        for p_row in ports:
            port = p_row["port"]
            limit = p_row["traffic_limit"]
            total_used = p_row["total_used"]
            status = p_row["status"]
            
            curr = current_counters.get(port, {"in": 0, "out": 0})
            
            last_in = self.last_counters.get((port, "in"))
            last_out = self.last_counters.get((port, "out"))
            
            if last_in is None:
                delta_in = 0
            elif curr["in"] < last_in:
                delta_in = curr["in"]
            else:
                delta_in = curr["in"] - last_in
                
            if last_out is None:
                delta_out = 0
            elif curr["out"] < last_out:
                delta_out = curr["out"]
            else:
                delta_out = curr["out"] - last_out
                
            self.last_counters[(port, "in")] = curr["in"]
            self.last_counters[(port, "out")] = curr["out"]
            
            if delta_in > 0 or delta_out > 0:
                self.db.add_traffic(port, delta_in, delta_out)
                total_used += (delta_in + delta_out)
                
            # Evaluate Limits
            if limit > 0 and total_used >= limit:
                if status == 'active':
                    self.db.set_port_status(port, 'blocked')
                    blocked_list_changed = True
                    print(f"[{datetime.now()}] Port {port} ({p_row['label']}) BLOCKED. Used: {format_bytes(total_used)} >= Limit: {format_bytes(limit)}")
            else:
                if status == 'blocked':
                    self.db.set_port_status(port, 'active')
                    blocked_list_changed = True
                    print(f"[{datetime.now()}] Port {port} ({p_row['label']}) UNBLOCKED. Used: {format_bytes(total_used)}")

        if blocked_list_changed and is_linux():
            updated_ports = self.db.get_ports()
            blocked_ports = [p["port"] for p in updated_ports if p["status"] == 'blocked']
            sync_blocking_rules(blocked_ports)


# Interactive CLI Dashboard & UI
class TUI:
    def __init__(self, db):
        self.db = db
        # buffers for live graphs
        self.server_speed_history = []
        self.port_speed_history = {} # key: port, value: list of last 15 speeds

    def clear_screen(self):
        print("\033[H\033[2J", end="")

    def print_menu_option(self, num, label):
        print(f"  {Colors.BOLD}{Colors.GREEN}{num}.{Colors.ENDC} {label}")

    def read_keypress_linux(self):
        import select
        import tty
        import termios
        old_settings = termios.tcgetattr(sys.stdin)
        try:
            tty.setcbreak(sys.stdin.fileno())
            if select.select([sys.stdin], [], [], 0.05)[0]:
                return sys.stdin.read(1)
        except Exception:
            pass
        finally:
            termios.tcsetattr(sys.stdin, termios.TCSADRAIN, old_settings)
        return None

    def print_app_header(self, subtitle="Dashboard"):
        """Draws a beautiful PortFlow branded header."""
        header_lines = [
            f"{Colors.BOLD}{Colors.WHITE}██████╗  ██████╗ ██████╗ ████████╗███████╗██╗      ██████╗ ██╗    ██╗{Colors.ENDC}",
            f"{Colors.BOLD}{Colors.CYAN}██╔══██╗██╔═══██╗██╔══██╗╚══██╔══╝██╔════╝██║     ██╔═══██╗██║    ██║{Colors.ENDC}",
            f"{Colors.BOLD}{Colors.CYAN}██████╔╝██║   ██║██████╔╝   ██║   █████╗  ██║     ██║   ██║██║ █╗ ██║{Colors.ENDC}",
            f"{Colors.BOLD}{Colors.BLUE}██╔═══╝ ██║   ██║██╔══██╗   ██║   ██╔══╝  ██║     ██║   ██║██║███╗██║{Colors.ENDC}",
            f"{Colors.BOLD}{Colors.BLUE}██║     ╚██████╔╝██║  ██║   ██║   ██║     ███████╗╚██████╔╝╚███╔███╔╝{Colors.ENDC}",
            f"{Colors.BOLD}{Colors.GRAY}╚═╝      ╚═════╝ ╚═╝  ╚═╝   ╚═╝   ╚═╝     ╚══════╝ ╚═════╝  ╚══╝╚══╝ {Colors.ENDC}",
            f"Created by: {Colors.CYAN}{Colors.BOLD}@AmirMff{Colors.ENDC}  │  Version: {Colors.GREEN}{VERSION}{Colors.ENDC}  │  Mode: {Colors.BOLD}{subtitle}{Colors.ENDC}"
        ]
        print(draw_panel("PortFlow", header_lines, width=84, color=Colors.BLUE))

    def run_live_speed(self):
        """Displays real-time upload/download speeds and sparkline graphs for all ports and server."""
        self.clear_screen()
        print(f"{Colors.BOLD}{Colors.GREEN}Entering Live Speed Monitor. Press any key to return to Main Menu...{Colors.ENDC}\n")
        
        daemon = TrafficMonitorDaemon(self.db)
        
        # Check initial values
        last_port_counters = daemon.read_counters()
        last_server_in, last_server_out = get_system_network_traffic()
        last_time = time.time()
        
        try:
            while True:
                time.sleep(1)
                
                # Check keyboard exit
                if is_linux():
                    if self.read_keypress_linux() is not None:
                        break
                else:
                    pass
                
                # Retrieve current counters
                curr_port_counters = daemon.read_counters()
                curr_server_in, curr_server_out = get_system_network_traffic()
                curr_time = time.time()
                dt = curr_time - last_time
                if dt <= 0:
                    dt = 1.0
                
                # Calculate server speed
                server_rx_speed = (curr_server_in - last_server_in) / dt
                server_tx_speed = (curr_server_out - last_server_out) / dt
                server_total_speed = server_rx_speed + server_tx_speed
                
                # Update server history
                self.server_speed_history.append(server_total_speed)
                if len(self.server_speed_history) > 30:
                    self.server_speed_history.pop(0)
                
                # Calculate port speeds
                speeds = {}
                for port, data in curr_port_counters.items():
                    last_data = last_port_counters.get(port, {"in": 0, "out": 0})
                    d_in = max(0, data["in"] - last_data["in"])
                    d_out = max(0, data["out"] - last_data["out"])
                    port_rx = d_in / dt
                    port_tx = d_out / dt
                    port_total = port_rx + port_tx
                    
                    speeds[port] = {
                        "rx": port_rx,
                        "tx": port_tx,
                        "total": port_total
                    }
                    
                    if port not in self.port_speed_history:
                        self.port_speed_history[port] = []
                    self.port_speed_history[port].append(port_total)
                    if len(self.port_speed_history[port]) > 15:
                        self.port_speed_history[port].pop(0)
                
                # Update last records
                last_port_counters = curr_port_counters
                last_server_in, last_server_out = curr_server_in, curr_server_out
                last_time = curr_time
                
                # Render screen
                self.clear_screen()
                self.print_app_header("Live Monitor")
                
                # Render Server Panel
                server_panel_lines = []
                if is_linux():
                    server_panel_lines.append(f"Download: {Colors.CYAN}{format_bytes(server_rx_speed)}/s{Colors.ENDC}  │  Upload: {Colors.BLUE}{format_bytes(server_tx_speed)}/s{Colors.ENDC}")
                    server_panel_lines.append(f"Accumulated total rx/tx: RX: {Colors.GRAY}{format_bytes(curr_server_in)}{Colors.ENDC} │ TX: {Colors.GRAY}{format_bytes(curr_server_out)}{Colors.ENDC}")
                    spark = get_sparkline(self.server_speed_history, width=30)
                    server_panel_lines.append(f"Network Trend: {Colors.BOLD}[ {Colors.GREEN}{spark}{Colors.ENDC}{Colors.BOLD} ] {Colors.CYAN}{format_bytes(server_total_speed)}/s{Colors.ENDC}")
                else:
                    sim_rx = sum(s["rx"] for s in speeds.values())
                    sim_tx = sum(s["tx"] for s in speeds.values())
                    server_panel_lines.append(f"Download: {Colors.CYAN}{format_bytes(sim_rx)}/s{Colors.ENDC}  │  Upload: {Colors.BLUE}{format_bytes(sim_tx)}/s{Colors.ENDC} (Simulated)")
                    spark = get_sparkline(self.server_speed_history, width=30)
                    server_panel_lines.append(f"Network Trend: {Colors.BOLD}[ {Colors.GREEN}{spark}{Colors.ENDC}{Colors.BOLD} ]{Colors.ENDC}")
                
                print(draw_panel("Live Server Bandwidth Monitor", server_panel_lines, width=84, color=Colors.CYAN))
                
                # Render Ports Panel
                ports_panel_lines = []
                ports_data = self.db.get_ports()
                
                if not ports_data:
                    ports_panel_lines.append("No ports are currently configured for monitoring.")
                else:
                    ports_panel_lines.append(f"{Colors.BOLD}{'Port':<8} {'Label/User':<15} {'Download/s':<13} {'Upload/s':<13} {'Live Trend (15s)':<17} {'Total/s':<12}{Colors.ENDC}")
                    ports_panel_lines.append(f"{Colors.GRAY}{'-'*79}{Colors.ENDC}")
                    
                    for p_row in ports_data:
                        port = p_row["port"]
                        label = p_row["label"]
                        status = p_row["status"]
                        
                        port_spd = speeds.get(port, {"rx": 0.0, "tx": 0.0, "total": 0.0})
                        rx_str = format_bytes(port_spd["rx"]) + "/s"
                        tx_str = format_bytes(port_spd["tx"]) + "/s"
                        tot_str = format_bytes(port_spd["total"]) + "/s"
                        
                        spark_history = self.port_speed_history.get(port, [])
                        port_spark = get_sparkline(spark_history, width=15)
                        
                        port_color = Colors.GREEN if status == 'active' else Colors.FAIL
                        p_label = label[:14]
                        
                        ports_panel_lines.append(
                            f"{port_color}{port:<8}{Colors.ENDC} {p_label:<15} {rx_str:<13} {tx_str:<13} "
                            f"{Colors.BOLD}[ {Colors.GREEN}{port_spark}{Colors.ENDC}{Colors.BOLD} ]{Colors.ENDC} {Colors.WHITE}{tot_str:<12}{Colors.ENDC}"
                        )
                
                print(draw_panel("Monitored Ports Real-time Activity", ports_panel_lines, width=84, color=Colors.GREEN))
                print(f"\n{Colors.GRAY}Press Ctrl+C or any key to return...{Colors.ENDC}")
                
        except KeyboardInterrupt:
            pass

    def run_multi_day_report(self, port, label):
        """Displays combined cumulative traffic report for manually selected days (Double-Column UI)."""
        with self.db.get_conn() as conn:
            cursor = conn.execute("""
                SELECT DISTINCT substr(timestamp, 1, 10) as date_only
                FROM traffic_history
                WHERE port = ?
                ORDER BY date_only DESC
                LIMIT 15
            """, (port,))
            dates = [row["date_only"] for row in cursor.fetchall()]
            
        if not dates:
            print(f"\n{Colors.FAIL}No traffic history recorded for this port yet.{Colors.ENDC}")
            input("\nPress Enter to return...")
            return
            
        self.clear_screen()
        self.print_app_header("Multi-Day Query")
        
        content = []
        content.append(f"{Colors.BOLD}Select dates to view cumulative report:{Colors.ENDC}")
        content.append(f"Format: {Colors.CYAN}'1,3'{Colors.ENDC} (specific days) │ {Colors.CYAN}'1-5'{Colors.ENDC} (range) │ {Colors.CYAN}'t'{Colors.ENDC} (today) │ {Colors.CYAN}'w'{Colors.ENDC} (week) │ {Colors.CYAN}'all'{Colors.ENDC}")
        content.append("")
        
        col1_len = (len(dates) + 1) // 2
        for i in range(col1_len):
            idx1 = i
            idx2 = i + col1_len
            
            d1 = dates[idx1]
            now_str = datetime.now().strftime("%Y-%m-%d")
            yest_str = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
            suffix1 = " (Today)" if d1 == now_str else (" (Yesterday)" if d1 == yest_str else "")
            col1_str = f"[{Colors.GREEN}{idx1 + 1}{Colors.ENDC}] {d1}{suffix1}"
            
            col2_str = ""
            if idx2 < len(dates):
                d2 = dates[idx2]
                suffix2 = " (Today)" if d2 == now_str else (" (Yesterday)" if d2 == yest_str else "")
                col2_str = f"[{Colors.GREEN}{idx2 + 1}{Colors.ENDC}] {d2}{suffix2}"
                
            raw_col1 = len(re.sub(r'\033\[[0-9;]*[a-zA-Z]', '', col1_str))
            spacing = " " * max(0, 36 - raw_col1)
            content.append(f"  {col1_str}{spacing}{col2_str}")
            
        print(draw_panel(f"Multi-Day Custom Report - Port {port}", content, width=84, color=Colors.CYAN))
        
        selection = input("\nEnter selection option(s): ").strip()
        if not selection:
            return
            
        selected_indices = set()
        selection_lower = selection.lower().strip()
        
        if selection_lower in ['t', 'today']:
            if len(dates) >= 1:
                selected_indices.add(0)
        elif selection_lower in ['y', 'yesterday']:
            if len(dates) >= 2:
                selected_indices.add(1)
        elif selection_lower in ['w', 'week']:
            for i in range(min(7, len(dates))):
                selected_indices.add(i)
        elif selection_lower == 'all':
            for i in range(len(dates)):
                selected_indices.add(i)
        else:
            try:
                parts = selection.split(",")
                for part in parts:
                    part = part.strip()
                    if "-" in part:
                        start, end = part.split("-")
                        for i in range(int(start), int(end) + 1):
                            selected_indices.add(i - 1)
                    else:
                        selected_indices.add(int(part) - 1)
            except Exception:
                print(f"{Colors.FAIL}Invalid input format. Use numbers like 1,2,5 or 1-4.{Colors.ENDC}")
                time.sleep(2)
                return
                
        valid_indices = [i for i in selected_indices if 0 <= i < len(dates)]
        if not valid_indices:
            print(f"{Colors.FAIL}No valid dates selected.{Colors.ENDC}")
            time.sleep(2)
            return
            
        selected_dates = [dates[i] for i in valid_indices]
        selected_dates.sort()
        
        # Query total traffic sum
        total_in = 0
        total_out = 0
        with self.db.get_conn() as conn:
            for date_str in selected_dates:
                cursor = conn.execute("""
                    SELECT SUM(bytes_in) as sum_in, SUM(bytes_out) as sum_out
                    FROM traffic_history
                    WHERE port = ? AND timestamp LIKE ?
                """, (port, f"{date_str}%"))
                row = cursor.fetchone()
                if row:
                    total_in += (row["sum_in"] or 0)
                    total_out += (row["sum_out"] or 0)
                    
        self.clear_screen()
        self.print_app_header("Cumulative Report")
        
        report_lines = []
        report_lines.append(f"{Colors.BOLD}Selected Dates ({len(selected_dates)} days):{Colors.ENDC}")
        report_lines.append(f"  {', '.join(selected_dates)}")
        report_lines.append("")
        report_lines.append(f"  Download (RX):    {Colors.GREEN}{format_bytes(total_in)}{Colors.ENDC}")
        report_lines.append(f"  Upload (TX):      {Colors.BLUE}{format_bytes(total_out)}{Colors.ENDC}")
        report_lines.append(f"  Total Traffic:    {Colors.BOLD}{Colors.WHITE}{format_bytes(total_in + total_out)}{Colors.ENDC}")
        report_lines.append(f"{Colors.GRAY}{'-'*79}{Colors.ENDC}")
        
        avg_in = total_in / len(selected_dates)
        avg_out = total_out / len(selected_dates)
        report_lines.append(f"  Daily Average:    {Colors.CYAN}{format_bytes(avg_in + avg_out)}{Colors.ENDC}  (Download avg: {format_bytes(avg_in)}, Upload avg: {format_bytes(avg_out)})")
        
        print(draw_panel(f"Cumulative Report Summary - Port {port} ({label})", report_lines, width=84, color=Colors.GREEN))
        input("\nPress Enter to return...")

    def run_history_report(self):
        """Displays historical traffic report for a specific port."""
        ports = self.db.get_ports()
        if not ports:
            print(f"\n{Colors.FAIL}No ports monitored yet.{Colors.ENDC}")
            input("\nPress Enter to continue...")
            return
            
        self.clear_screen()
        self.print_app_header("History Reports")
        
        port_list_lines = []
        for idx, p in enumerate(ports):
            port_list_lines.append(f"  [{Colors.GREEN}{idx + 1}{Colors.ENDC}] Port: {Colors.BOLD}{p['port']}{Colors.ENDC} │ User: {p['label']:<15} │ Status: {p['status']}")
        print(draw_panel("Select Port to Generate Report", port_list_lines, width=84, color=Colors.CYAN))
        
        try:
            choice = input(f"\nSelect a port index [1-{len(ports)}]: ").strip()
            if not choice:
                return
            idx = int(choice) - 1
            if idx < 0 or idx >= len(ports):
                print(f"{Colors.FAIL}Invalid Index.{Colors.ENDC}")
                time.sleep(1.5)
                return
        except ValueError:
            print(f"{Colors.FAIL}Please enter a number.{Colors.ENDC}")
            time.sleep(1.5)
            return
            
        target = ports[idx]
        port = target["port"]
        label = target["label"]
        limit = target["traffic_limit"]
        
        summary = self.db.get_port_summary(port)
        
        while True:
            self.clear_screen()
            self.print_app_header("Port Summary")
            
            sum_lines = []
            sum_lines.append(f"Current Status:     {Colors.STATUS_ACTIVE if target['status'] == 'active' else Colors.STATUS_BLOCKED}")
            sum_lines.append(f"Total Usage:        {Colors.BOLD}{Colors.WHITE}{format_bytes(target['total_used'])}{Colors.ENDC} / {format_bytes(limit) if limit > 0 else 'Unlimited'}")
            if limit > 0:
                sum_lines.append(f"Usage Progress:     {draw_progress_bar(target['total_used'], limit, width=25)}")
            sum_lines.append(f"Billing Cycle Reset: {target['last_reset']}")
            sum_lines.append(f"Monitoring Since:    {target['created_at']}")
            print(draw_panel(f"Report for Port {port} ({label})", sum_lines, width=84, color=Colors.CYAN))
            
            table_lines = []
            table_lines.append(f"{'Period':<18} │ {'Download (RX)':<15} │ {'Upload (TX)':<15} │ {'Total'}")
            table_lines.append(f"{Colors.GRAY}{'-'*79}{Colors.ENDC}")
            
            periods = [
                ("Today", summary["today"]),
                ("Yesterday", summary["yesterday"]),
                ("This Month", summary["this_month"]),
                ("Last Month", summary["last_month"]),
                ("All-Time", summary["all_time"])
            ]
            
            for name, data in periods:
                tot = data["in"] + data["out"]
                table_lines.append(f"{name:<18} │ {format_bytes(data['in']):<15} │ {format_bytes(data['out']):<15} │ {Colors.BOLD}{Colors.WHITE}{format_bytes(tot)}{Colors.ENDC}")
            print(draw_panel("Traffic Summaries", table_lines, width=84, color=Colors.BLUE))
            
            opt_lines = []
            opt_lines.append(f"  [{Colors.GREEN}1{Colors.ENDC}] Show Daily Traffic (Last 30 days chart)")
            opt_lines.append(f"  [{Colors.GREEN}2{Colors.ENDC}] Show Monthly Traffic (Last 12 months chart)")
            opt_lines.append(f"  [{Colors.GREEN}3{Colors.ENDC}] Custom Date Selection Report (Select specific days / ranges / shortcuts)")
            opt_lines.append(f"  [{Colors.GREEN}4{Colors.ENDC}] Return to Main Menu")
            print(draw_panel("Visual History & Report Options", opt_lines, width=84, color=Colors.GREEN))
            
            report_choice = input("\nSelect report option [1-4]: ").strip()
            
            if report_choice == "1":
                history = self.db.get_daily_history(port, 30)
                self.draw_history_chart(history, "Daily Traffic Report (Last 30 Days)")
            elif report_choice == "2":
                history = self.db.get_monthly_history(port)
                self.draw_history_chart(history, "Monthly Traffic Report (Last 12 Months)")
            elif report_choice == "3":
                self.run_multi_day_report(port, label)
            elif report_choice == "4":
                break
            
    def draw_history_chart(self, history, title):
        """Renders an elegant ASCII bar chart representation of the history."""
        self.clear_screen()
        self.print_app_header("ASCII Chart")
        
        if not history:
            print("\nNo history recorded yet.")
            input("\nPress Enter to return...")
            return
            
        max_total = max((h[1] + h[2]) for h in history)
        if max_total == 0:
            max_total = 1
            
        chart_width = 30
        chart_lines = []
        chart_lines.append(f"{'Date/Month':<12} │ {'Upload(Blue)/Download(Green) Chart':<32} │ {'Total Traffic':<12}")
        chart_lines.append(f"{Colors.GRAY}{'-'*79}{Colors.ENDC}")
        
        for date_str, rx, tx in history:
            tot = rx + tx
            filled_len = int(round(chart_width * (tot / max_total)))
            rx_len = int(round(filled_len * (rx / tot))) if tot > 0 else 0
            tx_len = filled_len - rx_len
            
            bar = f"{Colors.GREEN}{'█'*rx_len}{Colors.BLUE}{'█'*tx_len}{Colors.GRAY}{'░'*(chart_width - filled_len)}{Colors.ENDC}"
            chart_lines.append(f"{date_str:<12} │ {bar} │ {Colors.BOLD}{format_bytes(tot):<12}{Colors.ENDC} (rx: {format_bytes(rx)}, tx: {format_bytes(tx)})")
            
        chart_lines.append("")
        chart_lines.append(f"{Colors.GREEN}█{Colors.ENDC} Download (RX)   │   {Colors.BLUE}█{Colors.ENDC} Upload (TX)")
        
        print(draw_panel(title, chart_lines, width=84, color=Colors.GREEN))
        input("\nPress Enter to return...")

    def run_add_port(self):
        self.clear_screen()
        self.print_app_header("Add Port")
        add_lines = ["Fill in the details below to start monitoring a new network port."]
        print(draw_panel("Add Port to Monitor", add_lines, width=84, color=Colors.CYAN))
        
        try:
            port_str = input("\nEnter Port Number (1-65535): ").strip()
            if not port_str:
                return
            port = int(port_str)
            if port < 1 or port > 65535:
                raise ValueError("Port must be between 1 and 65535.")
                
            existing = self.db.get_port(port)
            if existing:
                print(f"\n{Colors.FAIL}Port {port} is already monitored by user '{existing['label']}'!{Colors.ENDC}")
                time.sleep(2)
                return
                
            label = input("Enter Owner Label / User Name: ").strip()
            if not label:
                label = f"User-{port}"
                
            limit_str = input("Enter Traffic Limit (e.g. 50G, 500M, 0 for Unlimited): ").strip()
            limit = 0
            if limit_str and limit_str != "0":
                limit = parse_bytes_input(limit_str)
                
            self.db.add_port(port, label, limit)
            print(f"\n{Colors.GREEN}✔ Port {port} successfully added for monitoring!{Colors.ENDC}")
            
            if is_linux():
                sync_monitoring_rules([p["port"] for p in self.db.get_ports()])
                
            time.sleep(1.5)
        except ValueError as ve:
            print(f"\n{Colors.FAIL}❌ Error: {ve}{Colors.ENDC}")
            input("\nPress Enter to continue...")

    def run_edit_port(self):
        ports = self.db.get_ports()
        if not ports:
            print(f"\n{Colors.FAIL}No ports monitored yet.{Colors.ENDC}")
            time.sleep(1.5)
            return
            
        self.clear_screen()
        self.print_app_header("Modify Port")
        
        list_lines = []
        for idx, p in enumerate(ports):
            list_lines.append(f"  [{Colors.GREEN}{idx + 1}{Colors.ENDC}] Port: {Colors.BOLD}{p['port']}{Colors.ENDC} │ User: {p['label']:<15} │ Limit: {format_bytes(p['traffic_limit'])}")
        print(draw_panel("Select Port to Modify", list_lines, width=84, color=Colors.CYAN))
        
        try:
            choice = input(f"\nSelect a port index [1-{len(ports)}]: ").strip()
            if not choice:
                return
            idx = int(choice) - 1
            if idx < 0 or idx >= len(ports):
                print(f"{Colors.FAIL}Invalid Index.{Colors.ENDC}")
                time.sleep(1.5)
                return
        except ValueError:
            print(f"{Colors.FAIL}Please enter a number.{Colors.ENDC}")
            time.sleep(1.5)
            return
            
        target = ports[idx]
        port = target["port"]
        
        print(f"\nEditing Port {Colors.BOLD}{port}{Colors.ENDC} (Current Label: '{target['label']}', Limit: {format_bytes(target['traffic_limit'])})")
        
        new_label = input(f"Enter New Label [Press Enter to keep '{target['label']}']: ").strip()
        if not new_label:
            new_label = target["label"]
            
        new_limit_str = input(f"Enter New Limit [Press Enter to keep, '0' for Unlimited]: ").strip()
        if new_limit_str == "":
            new_limit = target["traffic_limit"]
        else:
            try:
                new_limit = parse_bytes_input(new_limit_str)
            except ValueError as ve:
                print(f"{Colors.FAIL}Error: {ve}{Colors.ENDC}")
                time.sleep(2)
                return
                
        self.db.update_port(port, new_label, new_limit)
        print(f"\n{Colors.GREEN}✔ Port configuration updated successfully!{Colors.ENDC}")
        
        if is_linux():
            all_ports = self.db.get_ports()
            blocked_ports = [p["port"] for p in all_ports if p["status"] == 'blocked']
            sync_blocking_rules(blocked_ports)
            
        time.sleep(1.5)

    def run_delete_port(self):
        ports = self.db.get_ports()
        if not ports:
            print(f"\n{Colors.FAIL}No ports monitored yet.{Colors.ENDC}")
            time.sleep(1.5)
            return
            
        self.clear_screen()
        self.print_app_header("Remove Port")
        
        list_lines = []
        for idx, p in enumerate(ports):
            list_lines.append(f"  [{Colors.GREEN}{idx + 1}{Colors.ENDC}] Port: {Colors.BOLD}{p['port']}{Colors.ENDC} │ User: {p['label']}")
        print(draw_panel("Select Port to Remove", list_lines, width=84, color=Colors.CYAN))
        
        try:
            choice = input(f"\nSelect a port index to REMOVE [1-{len(ports)}]: ").strip()
            if not choice:
                return
            idx = int(choice) - 1
            if idx < 0 or idx >= len(ports):
                print(f"{Colors.FAIL}Invalid Index.{Colors.ENDC}")
                time.sleep(1.5)
                return
        except ValueError:
            print(f"{Colors.FAIL}Please enter a number.{Colors.ENDC}")
            time.sleep(1.5)
            return
            
        target = ports[idx]
        port = target["port"]
        
        confirm = input(f"{Colors.WARNING}Are you sure you want to STOP monitoring port {port} ({target['label']})? (y/N): {Colors.ENDC}").strip().lower()
        if confirm == 'y':
            self.db.delete_port(port)
            if is_linux():
                run_command(f"iptables -t mangle -D MONITOR_IN -p tcp --dport {port}")
                run_command(f"iptables -t mangle -D MONITOR_IN -p udp --dport {port}")
                run_command(f"iptables -t mangle -D MONITOR_OUT -p tcp --sport {port}")
                run_command(f"iptables -t mangle -D MONITOR_OUT -p udp --sport {port}")
                run_command(f"iptables -D MONITOR_BLOCK -p tcp --dport {port} -j DROP 2>/dev/null")
                run_command(f"iptables -D MONITOR_BLOCK -p tcp --sport {port} -j DROP 2>/dev/null")
                run_command(f"iptables -D MONITOR_BLOCK -p udp --dport {port} -j DROP 2>/dev/null")
                run_command(f"iptables -D MONITOR_BLOCK -p udp --sport {port} -j DROP 2>/dev/null")
            print(f"\n{Colors.GREEN}✔ Port {port} removed successfully.{Colors.ENDC}")
        else:
            print("\nOperation cancelled.")
        time.sleep(1.5)

    def run_reset_port(self):
        ports = self.db.get_ports()
        if not ports:
            print(f"\n{Colors.FAIL}No ports monitored yet.{Colors.ENDC}")
            time.sleep(1.5)
            return
            
        self.clear_screen()
        self.print_app_header("Reset Counter")
        
        list_lines = []
        for idx, p in enumerate(ports):
            list_lines.append(f"  [{Colors.GREEN}{idx + 1}{Colors.ENDC}] Port: {Colors.BOLD}{p['port']}{Colors.ENDC} │ User: {p['label']:<15} │ Used: {format_bytes(p['total_used'])}")
        print(draw_panel("Select Port to Reset Counter", list_lines, width=84, color=Colors.CYAN))
        
        try:
            choice = input(f"\nSelect a port index to RESET [1-{len(ports)}]: ").strip()
            if not choice:
                return
            idx = int(choice) - 1
            if idx < 0 or idx >= len(ports):
                print(f"{Colors.FAIL}Invalid Index.{Colors.ENDC}")
                time.sleep(1.5)
                return
        except ValueError:
            print(f"{Colors.FAIL}Please enter a number.{Colors.ENDC}")
            time.sleep(1.5)
            return
            
        target = ports[idx]
        port = target["port"]
        
        confirm = input(f"{Colors.WARNING}Reset usage counter for port {port} ({target['label']}) back to 0? (y/N): {Colors.ENDC}").strip().lower()
        if confirm == 'y':
            self.db.reset_port_counter(port)
            if is_linux():
                all_ports = self.db.get_ports()
                blocked_ports = [p["port"] for p in all_ports if p["status"] == 'blocked']
                sync_blocking_rules(blocked_ports)
            print(f"\n{Colors.GREEN}✔ Counter reset back to 0. Port unblocked if it was suspended.{Colors.ENDC}")
        else:
            print("\nCancelled.")
        time.sleep(1.5)

    def run_auto_update(self):
        """Fetches the latest code from GitHub and hot-reloads in-place."""
        self.clear_screen()
        self.print_app_header("Auto-Updater")
        
        update_lines = ["Connecting to GitHub repository to fetch the latest code..."]
        print(draw_panel("PortFlow Updater", update_lines, width=84, color=Colors.CYAN))
        
        raw_url = f"https://raw.githubusercontent.com/{GITHUB_REPO}/main/portflow.py"
        tmp_dest = "/tmp/portflow_new.py"
        
        stdout, stderr, code = run_command(f"curl -fsSL {raw_url} -o {tmp_dest} || wget -qO {tmp_dest} {raw_url}")
        if code != 0 or not os.path.exists(tmp_dest):
            print(f"\n{Colors.FAIL}❌ Failed to connect to GitHub. Error: {stderr or 'Connection failed'}{Colors.ENDC}")
            input("\nPress Enter to return...")
            return
            
        _, compile_err, compile_code = run_command(f"python3 -m py_compile {tmp_dest}")
        if compile_code != 0:
            print(f"\n{Colors.FAIL}❌ Downloaded script has syntax errors! Update aborted.{Colors.ENDC}")
            if os.path.exists(tmp_dest):
                os.remove(tmp_dest)
            input("\nPress Enter to return...")
            return
            
        current_script_path = os.path.abspath(__file__)
        try:
            import shutil
            shutil.copy2(tmp_dest, current_script_path)
            os.remove(tmp_dest)
            print(f"\n{Colors.GREEN}✔ Codebase successfully updated to latest!{Colors.ENDC}")
        except Exception as e:
            print(f"\n{Colors.FAIL}❌ Failed to write codebase update: {e}{Colors.ENDC}")
            print("Try running the TUI using sudo command.")
            input("\nPress Enter to return...")
            return
            
        if is_linux():
            print("Restarting PortFlow background service daemon...")
            run_command(f"systemctl restart {SERVICE_NAME}")
            
        print(f"\n{Colors.GREEN}=============================================={Colors.ENDC}")
        print(f"{Colors.GREEN}     PortFlow Updated and Hot-Reloaded!     {Colors.ENDC}")
        print(f"{Colors.GREEN}=============================================={Colors.ENDC}")
        input("\nPress Enter to reload the dashboard dynamically...")
        
        os.execv(sys.executable, ['python3', current_script_path])

    def run_uninstall(self):
        """Completely uninstalls PortFlow system files, systemd services, and clears firewall hooks."""
        self.clear_screen()
        self.print_app_header("Uninstall")
        
        confirm = input(f"{Colors.WARNING}Are you sure you want to completely UNINSTALL PortFlow? (y/N): {Colors.ENDC}").strip().lower()
        if confirm != 'y':
            return
            
        wipe_db = input(f"{Colors.WARNING}Do you want to delete the SQLite database (wiping all user traffic history)? (y/N): {Colors.ENDC}").strip().lower()
        
        print("\nStopping background daemon...")
        if is_linux():
            run_command("systemctl stop portflow 2>/dev/null")
            run_command("systemctl disable portflow 2>/dev/null")
            
            print("Removing systemd service file...")
            service_path = "/etc/systemd/system/portflow.service"
            if os.path.exists(service_path):
                try:
                    os.remove(service_path)
                except Exception as e:
                    print(f"Failed to remove service file: {e}")
                    
            run_command("systemctl daemon-reload")
            
            print("Removing command link...")
            bin_link = "/usr/local/bin/portflow"
            if os.path.exists(bin_link):
                try:
                    os.remove(bin_link)
                except Exception as e:
                    print(f"Failed to remove binary link: {e}")
                    
            # Detach and flush firewall chains
            print("Restoring firewall rules and cleaning custom iptables chains...")
            run_command("iptables -F MONITOR_BLOCK 2>/dev/null")
            run_command("iptables -D INPUT -j MONITOR_BLOCK 2>/dev/null")
            run_command("iptables -D FORWARD -j MONITOR_BLOCK 2>/dev/null")
            run_command("iptables -X MONITOR_BLOCK 2>/dev/null")
            
            run_command("iptables -t mangle -F MONITOR_IN 2>/dev/null")
            run_command("iptables -t mangle -F MONITOR_OUT 2>/dev/null")
            run_command("iptables -t mangle -D PREROUTING -j MONITOR_IN 2>/dev/null")
            run_command("iptables -t mangle -D POSTROUTING -j MONITOR_OUT 2>/dev/null")
            run_command("iptables -t mangle -X MONITOR_IN 2>/dev/null")
            run_command("iptables -t mangle -X MONITOR_OUT 2>/dev/null")

        print("Cleaning up files...")
        if wipe_db == 'y':
            if os.path.exists("/opt/portflow"):
                import shutil
                try:
                    shutil.rmtree("/opt/portflow")
                except Exception as e:
                    print(f"Failed to delete directory: {e}")
        else:
            script_dest = "/opt/portflow/portflow.py"
            if os.path.exists(script_dest):
                try:
                    os.remove(script_dest)
                except Exception as e:
                    print(f"Failed to remove script file: {e}")
                    
        print(f"\n{Colors.GREEN}==========================================={Colors.ENDC}")
        print(f"{Colors.GREEN}     PortFlow Successfully Uninstalled!     {Colors.ENDC}")
        print(f"{Colors.GREEN}==========================================={Colors.ENDC}")
        print("All service structures, commands, and rules have been cleaned up.")
        sys.exit(0)

    def get_system_status_lines(self):
        """Builds system info lines for print_system_status panel."""
        lines = []
        try:
            db_size = os.path.getsize(self.db.db_path)
            db_size_str = format_bytes(db_size)
        except Exception:
            db_size_str = "Unknown"
            
        lines.append(f"Database Path:      {Colors.CYAN}{self.db.db_path}{Colors.ENDC} ({db_size_str})")
        
        if is_linux():
            stdout, _, _ = run_command(f"systemctl is-active {SERVICE_NAME}")
            status = stdout.strip()
            if status == "active":
                status_str = f"{Colors.GREEN}Running (Active){Colors.ENDC}"
            else:
                status_str = f"{Colors.FAIL}Stopped (Inactive: {status}){Colors.ENDC}"
            lines.append(f"Daemon Service:     {status_str}")
        else:
            lines.append(f"Daemon Service:     {Colors.WARNING}Unavailable (Running locally/Windows mockup){Colors.ENDC}")
        return lines

    def main_menu(self):
        while True:
            self.clear_screen()
            self.print_app_header("Dashboard")
            
            sys_info = self.get_system_status_lines()
            print(draw_panel("PortFlow System Status", sys_info, width=84, color=Colors.CYAN))
            
            ports_data = self.db.get_ports()
            table_lines = []
            
            if not ports_data:
                table_lines.append(f"  {Colors.WARNING}No ports are currently configured for monitoring.{Colors.ENDC}")
                table_lines.append(f"  Please add a port using Option 3 below to begin.")
            else:
                table_lines.append(f"{Colors.BOLD}{'Port':<8} {'Label/User':<15} {'Total Used':<12} {'Limit':<12} {'Usage Status Bar':<22} {'Status':<10}{Colors.ENDC}")
                table_lines.append(f"{Colors.GRAY}{'-'*79}{Colors.ENDC}")
                
                for p in ports_data:
                    port = p["port"]
                    label = p["label"]
                    used = p["total_used"]
                    limit = p["traffic_limit"]
                    status = p["status"]
                    
                    status_lbl = Colors.STATUS_ACTIVE if status == 'active' else Colors.STATUS_BLOCKED
                    p_bar = draw_progress_bar(used, limit, width=15)
                    p_label = label[:14]
                    
                    table_lines.append(f"{Colors.BOLD}{port:<8}{Colors.ENDC} {p_label:<15} {format_bytes(used):<12} {format_bytes(limit) if limit > 0 else 'Unlimited':<12} {p_bar:<22} {status_lbl:<10}")
            
            print(draw_panel("Monitored Ports Summary Dashboard", table_lines, width=84, color=Colors.CYAN))
            
            # Operations Menu
            menu_lines = []
            menu_lines.append(f"  [{Colors.GREEN}1{Colors.ENDC}] Real-Time Speed Dashboard ({Colors.BOLD}Live Bandwidth & Sparklines{Colors.ENDC})")
            menu_lines.append(f"  [{Colors.GREEN}2{Colors.ENDC}] Detailed Port Reports & Date Selection History")
            menu_lines.append(f"  [{Colors.GREEN}3{Colors.ENDC}] Add New Monitored Port")
            menu_lines.append(f"  [{Colors.GREEN}4{Colors.ENDC}] Modify Monitored Port")
            menu_lines.append(f"  [{Colors.GREEN}5{Colors.ENDC}] Delete Monitored Port")
            menu_lines.append(f"  [{Colors.GREEN}6{Colors.ENDC}] Reset Port Traffic Counter (Start New Cycle / Unblock)")
            menu_lines.append(f"  [{Colors.GREEN}7{Colors.ENDC}] Restart Background Monitoring Daemon")
            menu_lines.append(f"  [{Colors.GREEN}8{Colors.ENDC}] Check for Updates / Update PortFlow (from GitHub)")
            menu_lines.append(f"  [{Colors.GREEN}9{Colors.ENDC}] Uninstall PortFlow")
            menu_lines.append(f"  [{Colors.GREEN}10{Colors.ENDC}] Exit")
            
            print(draw_panel("Menu Options", menu_lines, width=84, color=Colors.GREEN))
            
            choice = input("\nSelect Option [1-10]: ").strip()
            
            if choice == "1":
                self.run_live_speed()
            elif choice == "2":
                self.run_history_report()
            elif choice == "3":
                self.run_add_port()
            elif choice == "4":
                self.run_edit_port()
            elif choice == "5":
                self.run_delete_port()
            elif choice == "6":
                self.run_reset_port()
            elif choice == "7":
                if is_linux():
                    print("\nRestarting systemd service...")
                    stdout, stderr, code = run_command(f"systemctl restart {SERVICE_NAME}")
                    if code == 0:
                        print(f"{Colors.GREEN}✔ Service successfully restarted.{Colors.ENDC}")
                    else:
                        print(f"{Colors.FAIL}❌ Failed to restart service: {stderr}{Colors.ENDC}")
                else:
                    print(f"\n{Colors.FAIL}Restarting service is only supported on Linux/Ubuntu.{Colors.ENDC}")
                time.sleep(2)
            elif choice == "8":
                self.run_auto_update()
            elif choice == "9":
                self.run_uninstall()
            elif choice == "10" or choice.lower() == "exit":
                self.clear_screen()
                print("Goodbye!")
                break


# Service installer helper
def install_service():
    if not is_linux():
        print("Installation is only supported on Linux/Ubuntu.")
        sys.exit(1)
        
    if os.geteuid() != 0:
        print("Installer must be run as root (use sudo).")
        sys.exit(1)
        
    print("Installing PortFlow Background Daemon...")
    os.makedirs(DB_DIR, exist_ok=True)
    
    script_dest = os.path.join(DB_DIR, "portflow.py")
    import shutil
    shutil.copy2(os.path.abspath(__file__), script_dest)
    run_command(f"chmod +x {script_dest}")
    
    service_content = f"""[Unit]
Description=PortFlow Traffic Monitoring Daemon
After=network.target

[Service]
Type=simple
ExecStart=/usr/bin/python3 {script_dest} daemon
Restart=always
RestartSec=5
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
"""
    
    service_path = f"/etc/systemd/system/{SERVICE_NAME}.service"
    with open(service_path, "w") as f:
        f.write(service_content)
        
    bin_link = "/usr/local/bin/portflow"
    if os.path.exists(bin_link):
        os.remove(bin_link)
    os.symlink(script_dest, bin_link)
    
    run_command("systemctl daemon-reload")
    run_command(f"systemctl enable {SERVICE_NAME}")
    run_command(f"systemctl start {SERVICE_NAME}")
    
    print("\nInstallation Completed Successfully!")
    print(f"You can now run '{Colors.BOLD}portflow{Colors.ENDC}' command from anywhere to access the interactive menu.")
    print("The background service has been started and enabled on boot.")


# Entry point
if __name__ == "__main__":
    db = Database(DB_PATH)
    
    if len(sys.argv) > 1:
        mode = sys.argv[1].lower()
        if mode == "daemon":
            daemon = TrafficMonitorDaemon(db)
            daemon.run()
        elif mode == "install":
            install_service()
        elif mode == "sync":
            if is_linux():
                ports = db.get_ports()
                port_ids = [p["port"] for p in ports]
                blocked_ports = [p["port"] for p in ports if p["status"] == 'blocked']
                sync_monitoring_rules(port_ids)
                sync_blocking_rules(blocked_ports)
                print("Port rules manual synchronization done.")
            else:
                print("Sync only supported on Linux.")
        else:
            print(f"Unknown argument. Options: daemon, install, sync")
            print(f"Or run without arguments to launch the Interactive Menu dashboard.")
    else:
        tui = TUI(db)
        try:
            tui.main_menu()
        except KeyboardInterrupt:
            tui.clear_screen()
            print("Goodbye!")
