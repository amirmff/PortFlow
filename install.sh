#!/bin/bash

# ======================================================================
# PROJECT: PortFlow
# AUTHOR:  @AmirMff
# DESCRIPTION: Installer and Updater Script for PortFlow
# ======================================================================

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[0;33m'
NC='\033[0m' # No Color

echo -e "${GREEN}===========================================${NC}"
echo -e "${GREEN}        PortFlow Installer & Updater        ${NC}"
echo -e "${GREEN}            Created by @AmirMff            ${NC}"
echo -e "${GREEN}===========================================${NC}"

# Check if run as root
if [ "$EUID" -ne 0 ]; then
  echo -e "${RED}Error: Please run as root (sudo bash install.sh).${NC}"
  exit 1
fi

# Get the directory of the script
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
cd "$SCRIPT_DIR"

# Detect OS
if [ -f /etc/os-release ]; then
    . /etc/os-release
    OS=$NAME
else
    OS=$(uname -s)
fi

if [[ "$OS" != *"Ubuntu"* && "$OS" != *"Debian"* ]]; then
    echo -e "${YELLOW}Warning: This script is designed for Ubuntu/Debian. Continuing anyway...${NC}"
fi

# Check if already installed
if [ -f "/opt/portflow/portflow.py" ] || [ -f "/usr/local/bin/portflow" ]; then
    echo -e "${YELLOW}PortFlow is already installed on this server.${NC}"
    echo -e "Please select an action:"
    echo -e "  [1] Update PortFlow (Preserves Database/User History)"
    echo -e "  [2] Reinstall PortFlow (Overwrites code, option to wipe Database)"
    echo -e "  [3] Uninstall PortFlow (Completely removes PortFlow and restores Firewall)"
    echo -e "  [4] Cancel"
    read -p "Enter choice [1-4]: " choice
    
    case $choice in
        1)
            echo -e "\n${YELLOW}Starting PortFlow Update...${NC}"
            ;;
        2)
            echo -e "\n${YELLOW}Starting PortFlow Reinstallation...${NC}"
            read -p "Do you want to completely WIPE the SQLite database (all user history)? (y/N): " wipe_db
            if [[ "$wipe_db" =~ ^[Yy]$ ]]; then
                echo -e "${YELLOW}Wiping database...${NC}"
                rm -f /opt/portflow/portflow.db
            else
                echo -e "${GREEN}Preserving database...${NC}"
            fi
            ;;
        3)
            echo -e "\n${YELLOW}Uninstalling PortFlow...${NC}"
            read -p "Do you want to delete the SQLite database (all user history)? (y/N): " wipe_db
            
            echo -e "Stopping and disabling service..."
            systemctl stop portflow 2>/dev/null
            systemctl disable portflow 2>/dev/null
            
            echo -e "Removing systemd configurations and commands..."
            rm -f /etc/systemd/system/portflow.service
            rm -f /usr/local/bin/portflow
            systemctl daemon-reload 2>/dev/null
            
            # Detach firewall rules
            echo -e "Restoring firewall rules (unblocking ports)..."
            iptables -F MONITOR_BLOCK 2>/dev/null
            iptables -D INPUT -j MONITOR_BLOCK 2>/dev/null
            iptables -D FORWARD -j MONITOR_BLOCK 2>/dev/null
            iptables -X MONITOR_BLOCK 2>/dev/null
            
            iptables -t mangle -F MONITOR_IN 2>/dev/null
            iptables -t mangle -F MONITOR_OUT 2>/dev/null
            iptables -t mangle -D PREROUTING -j MONITOR_IN 2>/dev/null
            iptables -t mangle -D POSTROUTING -j MONITOR_OUT 2>/dev/null
            iptables -t mangle -X MONITOR_IN 2>/dev/null
            iptables -t mangle -X MONITOR_OUT 2>/dev/null
            
            echo -e "Cleaning up files..."
            if [[ "$wipe_db" =~ ^[Yy]$ ]]; then
                rm -rf /opt/portflow
            else
                rm -f /opt/portflow/portflow.py
            fi
            
            echo -e "${GREEN}===========================================${NC}"
            echo -e "${GREEN}   PortFlow Uninstalled Successfully!      ${NC}"
            echo -e "${GREEN}===========================================${NC}"
            exit 0
            ;;
        *)
            echo -e "Cancelled. Exiting."
            exit 0
            ;;
    esac
fi

# Install/Update dependencies
echo -e "\n${YELLOW}[1/3] Installing system packages (python3, sqlite3, iptables)...${NC}"
apt-get update -y
apt-get install -y python3 sqlite3 iptables curl wget

# Check and download portflow.py if not present locally (for remote one-liner installation)
if [ ! -f "portflow.py" ]; then
    echo -e "${YELLOW}portflow.py not found locally. Downloading from GitHub...${NC}"
    curl -fsSL https://raw.githubusercontent.com/AmirMff/PortFlow/main/portflow.py -o portflow.py || \
    wget -qO portflow.py https://raw.githubusercontent.com/AmirMff/PortFlow/main/portflow.py
    
    if [ ! -f "portflow.py" ]; then
        echo -e "${RED}Error: Failed to download portflow.py from GitHub!${NC}"
        echo -e "${RED}Please verify internet connection and repository path.${NC}"
        exit 1
    fi
fi

# Run python configuration installer (overwrites /opt/portflow/portflow.py and updates service, but preserves db)
echo -e "\n${YELLOW}[2/3] Configuring daemon and systemd service...${NC}"
python3 portflow.py install

echo -e "\n${YELLOW}[3/3] Synchronizing configuration...${NC}"
# Setup default iptables rules if needed
if [ -f "/usr/local/bin/portflow" ]; then
    /usr/local/bin/portflow sync
fi

echo -e "\n${GREEN}===========================================${NC}"
echo -e "${GREEN}    PortFlow Configured Successfully!      ${NC}"
echo -e "${GREEN}===========================================${NC}"
echo -e "To access the interactive dashboard, run:"
echo -e "  ${GREEN}portflow${NC}"
echo -e ""
echo -e "To check daemon logs, run:"
echo -e "  ${YELLOW}journalctl -u portflow -f${NC}"
echo -e "==========================================="
