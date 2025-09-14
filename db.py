# db.py
import sqlite3
import json
from datetime import datetime

def init_db():
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    
    # Create users table
    c.execute('''CREATE TABLE IF NOT EXISTS users
                 (user_id INTEGER PRIMARY KEY, 
                  username TEXT,
                  first_name TEXT,
                  last_name TEXT,
                  join_date TEXT,
                  status TEXT DEFAULT 'active',
                  is_admin INTEGER DEFAULT 0)''')
    
    # Create stats table
    c.execute('''CREATE TABLE IF NOT EXISTS stats
                 (user_id INTEGER,
                  date TEXT,
                  checks INTEGER DEFAULT 0,
                  approved INTEGER DEFAULT 0,
                  declined INTEGER DEFAULT 0,
                  PRIMARY KEY (user_id, date))''')
    
    conn.commit()
    conn.close()

def add_user(user_id, username, first_name, last_name, is_admin=False):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    
    c.execute("INSERT OR REPLACE INTO users (user_id, username, first_name, last_name, join_date, status, is_admin) VALUES (?, ?, ?, ?, ?, ?, ?)",
              (user_id, username, first_name, last_name, datetime.now().isoformat(), 'active', 1 if is_admin else 0))
    
    conn.commit()
    conn.close()

def remove_user(user_id):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    
    c.execute("UPDATE users SET status = 'inactive' WHERE user_id = ?", (user_id,))
    
    conn.commit()
    conn.close()

def is_admin(user_id):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    
    c.execute("SELECT is_admin FROM users WHERE user_id = ? AND status = 'active'", (user_id,))
    result = c.fetchone()
    
    conn.close()
    return result is not None and result[0] == 1

def is_user_allowed(user_id):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    
    c.execute("SELECT user_id FROM users WHERE user_id = ? AND status = 'active'", (user_id,))
    result = c.fetchone()
    
    conn.close()
    return result is not None

def get_all_users():
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    
    c.execute("SELECT user_id, username, first_name, last_name, join_date, is_admin FROM users WHERE status = 'active'")
    users = c.fetchall()
    
    conn.close()
    return users

def update_stats(user_id, approved=False, declined=False):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    
    today = datetime.now().strftime("%Y-%m-%d")
    
    # Get current stats
    c.execute("SELECT checks, approved, declined FROM stats WHERE user_id = ? AND date = ?", (user_id, today))
    result = c.fetchone()
    
    if result:
        checks, appr, decl = result
        checks += 1
        if approved:
            appr += 1
        if declined:
            decl += 1
        c.execute("UPDATE stats SET checks = ?, approved = ?, declined = ? WHERE user_id = ? AND date = ?",
                  (checks, appr, decl, user_id, today))
    else:
        checks = 1
        appr = 1 if approved else 0
        decl = 1 if declined else 0
        c.execute("INSERT INTO stats (user_id, date, checks, approved, declined) VALUES (?, ?, ?, ?, ?)",
                  (user_id, today, checks, appr, decl))
    
    conn.commit()
    conn.close()

def get_user_stats(user_id):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    
    c.execute("SELECT SUM(checks), SUM(approved), SUM(declined) FROM stats WHERE user_id = ?", (user_id,))
    result = c.fetchone()
    
    conn.close()
    return result or (0, 0, 0)

# Initialize database when imported
init_db()

# Add owner as admin (this will run when the module is imported)
owner_id = 7659578943
add_user(owner_id, "owner", "Bot", "Owner", is_admin=True)