import requests, re, sqlite3, threading, time, os, sys
try:
    import telebot
except:
    os.system("pip install pyTelegramBotAPI")
    import telebot
from telebot import *
from colorama import Fore
from db import *
from proxy_manager import proxy_manager
from config import bot_config

# Increase recursion limit to prevent errors
sys.setrecursionlimit(10000)

sto = {"stop": False}
token = "7708707857:AAEftm82uCm4TaC4OSqK9mUCJLAnFIi2ock" 
bot = telebot.TeleBot(token, parse_mode="HTML")

# Channel IDs
# Global variables - use config instead of hardcoded values
use_proxies = bot_config.get("use_proxies", False)
LOGS_CHANNEL_ID = bot_config.get("log_channel_id", "-1002807953484")
OWNER_ID = bot_config.get("owner_id", 7659578943)

# Global variables
use_proxies = False

# Proxy management functions
def get_valid_proxy():
    """Get a valid proxy, automatically removing dead ones"""
    global use_proxies
    
    if not use_proxies:
        return None
    
    # Try to get a random proxy
    proxy = proxy_manager.get_random_proxy()
    if proxy:
        return proxy
    
    # If no valid proxies found, try to validate and get one
    bot.send_message(OWNER_ID, "🔄 No valid proxies found, validating all proxies...")
    valid_count, total_count = proxy_manager.validate_and_remove_dead_proxies()
    
    if valid_count > 0:
        bot.send_message(OWNER_ID, f"✅ Found {valid_count} valid proxies after validation")
        return proxy_manager.get_random_proxy()
    else:
        bot.send_message(OWNER_ID, "❌ No working proxies found after validation! Switching to direct mode.")
        use_proxies = False
        return None

def Tele_with_proxy(cx, proxy_str=None):
    """Wrapper to call Tele with direct proxy dict (no env vars)."""
    try:
        from GATEAU import Tele as OriginalTele
        
        # Parse the proxy string into a requests-compatible dict
        proxy_dict = None
        if proxy_str:
            proxy_dict = proxy_manager._parse_proxy(proxy_str)
        
        # Call the original Tele function with the proxy
        result = OriginalTele(cx, proxies=proxy_dict)
        return result
        
    except Exception as e:
        # If proxy is causing issues, remove it and notify
        try:
            if proxy_str:
                proxy_manager.remove_proxy(proxy_str)
                bot.send_message(OWNER_ID, f"❌ Proxy removed (dead): {proxy_str}\nReason: {e}")
        except Exception as proxy_error:
            print(f"Error removing proxy: {proxy_error}")
        
        return f"Error: {e}"

def periodic_proxy_validation():
    """Periodically validate proxies to remove dead ones"""
    while True:
        time.sleep(300)  # Check every 5 minutes
        if use_proxies and proxy_manager.proxies:
            valid_count, total_count = proxy_manager.validate_and_remove_dead_proxies()
            if valid_count == 0:
                bot.send_message(OWNER_ID, "⚠️ All proxies are dead after periodic check! Switching to direct mode.")
                use_proxies = False
            elif valid_count < total_count:
                bot.send_message(OWNER_ID, f"🔄 Periodic proxy check: {valid_count}/{total_count} proxies alive")

# Start the periodic validation thread
validation_thread = threading.Thread(target=periodic_proxy_validation)
validation_thread.daemon = True
validation_thread.start()

# Admin commands
@bot.message_handler(commands=["proxy"])
def proxy_command(message):
    user_id = message.from_user.id
    if not is_admin(user_id):
        bot.reply_to(message, "❌ You are not authorized to use this command.")
        return
    
    global use_proxies
    args = message.text.split()
    
    if len(args) == 1:
        status = proxy_manager.get_status()
        bot.reply_to(message, f"🔧 Proxy Status:\nTotal: {status['total']}\nValid: {status['valid']}\nLast Check: {status['last_check']}\nEnabled: {use_proxies}")
        return
    
    if args[1] == "on":
        use_proxies = True
        bot_config.set("use_proxies", True)
        # Validate proxies when turning on
        valid_count, total_count = proxy_manager.validate_and_remove_dead_proxies()
        bot.reply_to(message, f"✅ Proxy mode enabled\nValid proxies: {valid_count}/{total_count}")
    elif args[1] == "off":
        use_proxies = False
        bot_config.set("use_proxies", False)
        bot.reply_to(message, "❌ Proxy mode disabled")
    # ... rest of the proxy command
    elif args[1] == "check":
        bot.reply_to(message, "🔄 Checking and removing dead proxies...")
        valid_count, total_count = proxy_manager.validate_and_remove_dead_proxies()
        
        response = f"🔧 Proxy Check Results:\nValid: {valid_count}/{total_count}\n\n"
        if valid_count > 0:
            response += "Live proxies:\n"
            for i, proxy in enumerate(proxy_manager.valid_proxies[:10]):  # Show first 10
                response += f"{i+1}. {proxy}\n"
            if valid_count > 10:
                response += f"... and {valid_count - 10} more\n"
        else:
            response += "⚠️ No working proxies found!"
            bot.send_message(OWNER_ID, "⚠️ All proxies are dead! Please add new proxies.")
        
        bot.reply_to(message, response)
    else:
        bot.reply_to(message, "❌ Usage: /proxy [on|off|check]")

@bot.message_handler(commands=["addproxy"])
def add_proxy_command(message):
    user_id = message.from_user.id
    if not is_admin(user_id):
        bot.reply_to(message, "❌ You are not authorized to use this command.")
        return
    
    if message.reply_to_message and message.reply_to_message.text:
        proxy_text = message.reply_to_message.text
        count = proxy_manager.load_proxies(proxy_text)
        bot.reply_to(message, f"✅ Loaded {count} proxies. Use /proxy check to validate them.")
    else:
        bot.reply_to(message, "❌ Please reply to a message containing proxies (one per line)")

@bot.message_handler(commands=["add"])
def add_user_command(message):
    user_id = message.from_user.id
    if not is_admin(user_id):
        bot.reply_to(message, "❌ You are not authorized to use this command.")
        return
    
    try:
        if message.reply_to_message:
            target_id = message.reply_to_message.from_user.id
            target_username = message.reply_to_message.from_user.username or "unknown"
            target_first = message.reply_to_message.from_user.first_name or "User"
            target_last = message.reply_to_message.from_user.last_name or ""
        else:
            args = message.text.split()
            if len(args) < 2:
                bot.reply_to(message, "❌ Usage: /add <user_id> or reply to a user's message with /add")
                return
            target_id = int(args[1])
            target_username = "unknown"
            target_first = "User"
            target_last = ""
        
        add_user(target_id, target_username, target_first, target_last)
        bot.reply_to(message, f"✅ User {target_id} has been added successfully!")
        
    except Exception as e:
        bot.reply_to(message, f"❌ Error adding user: {str(e)}")

@bot.message_handler(commands=["remove"])
def remove_user_command(message):
    user_id = message.from_user.id
    if not is_admin(user_id):
        bot.reply_to(message, "❌ You are not authorized to use this command.")
        return
    
    try:
        args = message.text.split()
        if len(args) < 2:
            bot.reply_to(message, "❌ Usage: /remove <user_id>")
            return
        
        target_id = int(args[1])
        remove_user(target_id)
        bot.reply_to(message, f"✅ User {target_id} has been removed successfully!")
        
    except Exception as e:
        bot.reply_to(message, f"❌ Error removing user: {str(e)}")

@bot.message_handler(commands=["config"])
def config_command(message):
    user_id = message.from_user.id
    if not is_admin(user_id):
        bot.reply_to(message, "❌ You are not authorized to use this command.")
        return
    
    args = message.text.split()
    
    if len(args) == 1:
        # Show current configuration
        config_text = "⚙️ Bot Configuration:\n\n"
        for key, value in bot_config.config.items():
            if key not in ['valid_proxies']:  # Skip large lists
                config_text += f"{key}: {value}\n"
        bot.reply_to(message, config_text)
    elif args[1] == "reload":
        bot_config.load_config()
        proxy_manager.load_config()
        bot.reply_to(message, "✅ Configuration reloaded")
    elif args[1] == "reset":
        bot_config.config = bot_config.default_config.copy()
        bot_config.save_config()
        bot.reply_to(message, "✅ Configuration reset to defaults")

def periodic_proxy_validation():
    """Periodically validate proxies to remove dead ones"""
    while True:
        interval = bot_config.get("validation_interval", 300)
        time.sleep(interval)
        
        if bot_config.get("use_proxies", False) and proxy_manager.proxies:
            valid_count, total_count = proxy_manager.validate_and_remove_dead_proxies()
            if valid_count == 0:
                bot.send_message(OWNER_ID, "⚠️ All proxies are dead after periodic check! Switching to direct mode.")
                bot_config.set("use_proxies", False)
            elif valid_count < total_count:
                bot.send_message(OWNER_ID, f"🔄 Periodic proxy check: {valid_count}/{total_count} proxies alive")


@bot.message_handler(commands=["users"])
def list_users_command(message):
    user_id = message.from_user.id
    if not is_admin(user_id):
        bot.reply_to(message, "❌ You are not authorized to use this command.")
        return
    
    users = get_all_users()
    if not users:
        bot.reply_to(message, "❌ No users found.")
        return
    
    user_list = "👥 Registered Users:\n\n"
    for user in users:
        user_id, username, first_name, last_name, join_date, is_admin = user
        admin_status = "👑 Admin" if is_admin else "👤 User"
        user_list += f"{admin_status}: {user_id} - @{username} ({first_name} {last_name})\nJoined: {join_date[:10]}\n\n"
    
    bot.reply_to(message, user_list)

@bot.message_handler(commands=["stats"])
def user_stats_command(message):
    user_id = message.from_user.id
    if not is_admin(user_id):
        bot.reply_to(message, "❌ You are not authorized to use this command.")
        return
    
    try:
        args = message.text.split()
        if len(args) < 2:
            target_id = user_id
        else:
            target_id = int(args[1])
        
        total, approved, declined = get_user_stats(target_id)
        if total > 0:
            success_rate = approved/total*100
            bot.reply_to(message, f"📊 Stats for user {target_id}:\n\nTotal Checks: {total}\nApproved: {approved}\nDeclined: {declined}\nSuccess Rate: {success_rate:.2f}%")
        else:
            bot.reply_to(message, "No stats available for this user")
        
    except Exception as e:
        bot.reply_to(message, f"❌ Error getting stats: {str(e)}")

@bot.message_handler(commands=["makeadmin"])
def make_admin_command(message):
    user_id = message.from_user.id
    if user_id != OWNER_ID:
        bot.reply_to(message, "❌ Only the bot owner can use this command.")
        return
    
    try:
        args = message.text.split()
        if len(args) < 2:
            bot.reply_to(message, "❌ Usage: /makeadmin <user_id>")
            return
        
        target_id = int(args[1])
        conn = sqlite3.connect('users.db')
        c = conn.cursor()
        c.execute("UPDATE users SET is_admin = 1 WHERE user_id = ?", (target_id,))
        conn.commit()
        conn.close()
        
        bot.reply_to(message, f"✅ User {target_id} is now an admin!")
        
    except Exception as e:
        bot.reply_to(message, f"❌ Error making user admin: {str(e)}")

# User commands
@bot.message_handler(commands=["stop"])
def stop_command(message):
    user_id = message.from_user.id
    if not is_user_allowed(user_id):
        bot.reply_to(message, "❌ You are not authorized to use this bot.")
        return
    
    sto.update({"stop": True})
    bot.reply_to(message, '⏹️ Stopping the check process...')

@bot.message_handler(commands=["start", "help"])
def start_command(message):
    user_id = message.from_user.id
    username = message.from_user.username or "unknown"
    first_name = message.from_user.first_name or "User"
    last_name = message.from_user.last_name or ""
    
    if not is_user_allowed(user_id):
        bot.reply_to(message, "❌ You are not authorized to use this bot. Please contact the admin.")
        return
    
    admin_status = is_admin(user_id)
    
    if admin_status:
        welcome_msg = f"👑 Welcome back, Admin {first_name}!\n\nCommands:\n/add - Add user\n/remove - Remove user\n/users - List users\n/stats - Check stats\n/stop - Stop checking\n/proxy - Proxy management"
    else:
        welcome_msg = f"👋 Welcome {first_name}!\n\nSend me a combo file to start checking credit cards."
    
    bot.send_message(message.chat.id, welcome_msg)

@bot.message_handler(content_types=["document"])
def main(message):
    global use_proxies
    user_id = message.from_user.id
    if not is_user_allowed(user_id):
        bot.reply_to(message, "❌ You are not authorized to use this bot.")
        return
    
    first_name = message.from_user.first_name
    last_name = message.from_user.last_name or ""
    name = f"{first_name} {last_name}"
    
    risk = 0
    bad = 0
    ok = 0
    
    ko = bot.reply_to(message, f"#－ WELCOME {name} I WILL NOW START CHECK").message_id
    
    try:
        ee = bot.download_file(bot.get_file(message.document.file_id).file_path)
        with open("combo.txt", "wb") as w:
            w.write(ee)
    except Exception as e:
        bot.reply_to(message, f"❌ Error downloading file: {str(e)}")
        return
    
    sto.update({"stop": False})
    
    with open("combo.txt") as file:
        lino = file.readlines()
        lino = [line.rstrip() for line in lino]
        total = len(lino)
        
        for cc_line in lino:
            if sto["stop"]:
                break
            
            # Get valid proxy (automatically removes dead ones)
            current_proxy = get_valid_proxy()
            
            # Parse the card details
            card_parts = cc_line.split('|')
            if len(card_parts) < 4:
                print(f"Skipping invalid card format: {cc_line}")
                bad += 1
                continue
                
            cc = card_parts[0].strip()
            bin_code = cc[:6]
            url = f"https://ompro.dev/bin.php?Bin={bin_code}"
            
            try:
                # Use the proxy for bin check too
                session = requests.Session()
                if current_proxy:
                    proxy_dict = proxy_manager._parse_proxy(current_proxy)
                    session.proxies = proxy_dict
                
                req = session.get(url, timeout=10).json()
                brand = req.get('Brand', '-----------')
                card_type = req.get('Credit/Debit', '-----------')
                card_subtype = req.get('Card Type', '-----')
                issuer = req.get('Issuer', '--------')
                country = req.get('Country Name', '-----------')
                
                ii = f"{brand}-{card_type}-{card_subtype}"
                bank = issuer
                do = country
                
            except Exception as e:
                print(f"Bin check error: {e}")
                ii = "----------"
                bank = "--------"
                do = "-----------"
            
            mes_keyboard = types.InlineKeyboardMarkup(row_width=1)
            GALD1 = types.InlineKeyboardButton(f"• {cc_line} •", callback_data='u8')
            GALD3 = types.InlineKeyboardButton(f"• 𝗔𝗽𝗽𝗿𝗼𝘃𝗲𝗱 ✅ : [ {ok} ] •", callback_data='u2')
            GALD4 = types.InlineKeyboardButton(f"• 𝗗𝗲𝗰𝗹𝗶𝗻𝗲𝗱 ❌  : [ {bad} ] •", callback_data='u1')
            risk6 = types.InlineKeyboardButton(f"• 𝗥𝗜𝗦𝗞 🥲  : [ {risk} ] •", callback_data='u1')
            GALD5 = types.InlineKeyboardButton(f"• 𝗧𝗢𝗧𝗔𝗟 🔥  : [ {total} ] •", callback_data='u1')
            mes_keyboard.add(GALD1, GALD3, GALD4, risk6, GALD5)
            
            bot.edit_message_text(
                chat_id=message.chat.id,
                message_id=ko,
                text=f'HELLO {name}, PLEASE WAIT FOR CHECK COMBO AND SEND HIT.\nProxy: {"✅" if current_proxy else "❌"}\nLive proxies: {len(proxy_manager.valid_proxies)}',
                parse_mode='markdown',
                reply_markup=mes_keyboard
            )
            
            try:
                # Use the proxy wrapper function
                last = Tele_with_proxy(cc_line, current_proxy)
            except Exception as e:
                print(f"Error checking card {cc_line}: {e}")
                last = f"Error: {str(e)}"
                
                # Remove bad proxy if it caused the error
                if current_proxy:
                    try:
                        proxy_manager.remove_proxy(current_proxy)
                        print(f"Removed bad proxy: {current_proxy}")
                        # Update the status message
                        bot.edit_message_text(
                            chat_id=message.chat.id,
                            message_id=ko,
                            text=f'HELLO {name}, PLEASE WAIT FOR CHECK COMBO AND SEND HIT.\nProxy: ❌ (Removed dead proxy)\nLive proxies: {len(proxy_manager.valid_proxies)}',
                            parse_mode='markdown',
                            reply_markup=mes_keyboard
                        )
                    except Exception as proxy_error:
                        print(f"Error removing proxy: {proxy_error}")
            
            # Check the result
            if "risk" in last.lower():
                risk += 1
                print(Fore.YELLOW + cc_line + "->" + Fore.CYAN + last)
            elif "approved" in last.lower() and "✅" in last:
                ok += 1
                update_stats(user_id, approved=True)
                print(Fore.YELLOW + cc_line + "->" + Fore.GREEN + last)
                
                respo = f'''
𝗔𝗽𝗽𝗿𝗼𝘃𝗲𝗱 ✅

𝗖𝗖 ⇾ {cc_line}
𝗚𝗮𝘁𝗲𝘄𝗮𝘆 ⇾ Stripe Auth
𝗥𝗲𝘀𝗽𝗼𝗻𝘀𝗲 ⇾ Approved ✅

𝗕𝗜𝗡 𝗜𝗻𝗳𝗼: {ii}
𝗕𝗮𝗻𝗸: {bank}
𝗖𝗼𝘂𝗻𝘁𝗿𝘆: {do}

±++++++++++++++++++++++++++++
'''
                bot.reply_to(message, respo)
                
                try:
                    bot.send_message(LOGS_CHANNEL_ID, respo)
                except Exception as e:
                    print(f"Failed to send to logs channel: {e}")
                
                with open("hit.txt", "a") as f:
                    f.write(respo + "\n")
            else:
                bad += 1
                update_stats(user_id, declined=True)
                print(Fore.YELLOW + cc_line + "->" + Fore.RED + last)
        
        if not sto["stop"]:
            bot.reply_to(message, '✅ Combo check completed!')

def auto_check_proxies():
    time.sleep(5)
    if proxy_manager.proxies:
        valid_count, total_count = proxy_manager.validate_and_remove_dead_proxies()
        if valid_count == 0:
            bot.send_message(OWNER_ID, "⚠️ No working proxies found on startup!")
        else:
            bot.send_message(OWNER_ID, f"✅ {valid_count} proxies working on startup")

proxy_check_thread = threading.Thread(target=auto_check_proxies)
proxy_check_thread.daemon = True
proxy_check_thread.start()

# Initialize database
if os.path.exists('users.db'):
    os.remove('users.db')
init_db()
add_user(OWNER_ID, "owner", "Bot", "Owner", is_admin=True)

print("STARTED BOT WITH PROXY SUPPORT AND LOGGING")
bot.infinity_polling()