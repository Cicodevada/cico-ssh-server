import socket
import threading
import sys
import os
import pty
import select
import paramiko
import struct
import fcntl
import termios
import ctypes
import ctypes.util
import pwd

# --- CONFIGURAÇÕES GLOBAIS ---
CONFIG_FILE = 'cico_sshd_config'
HOST_KEY_FILE = 'host.key'

def load_config():
    port = 22 # Fallback de segurança (se tudo der errado)
    
    default_config = "# Arquivo de configuração do Cico SSH Server\n# Formato: Chave Valor\n\nPort 3065\n"
    
    try:
        # 1. Se não existe, tenta criar com o padrão 3065
        if not os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, 'w') as f:
                    f.write(default_config)
                print(f"ℹ️  Arquivo {CONFIG_FILE} criado automaticamente.")
            except Exception as e:
                print(f"⚠️  Não foi possível criar arquivo de config: {e}")

        # 2. Tenta ler a configuração
        if os.path.exists(CONFIG_FILE):
            with open(CONFIG_FILE, 'r') as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith('#'):
                        continue
                    parts = line.split()
                    if len(parts) >= 2:
                        key = parts[0]
                        if key == 'Port':
                            try:
                                port = int(parts[1])
                            except:
                                print(f"⚠️  Porta inválida no config, mantendo {port}")
    except Exception as e:
        print(f"⚠️  Erro crítico ao carregar configurações: {e}. Usando porta {port}.")
        
    return port

PORT = load_config()

# Função auxiliar para substituir o módulo 'crypt' (deprecated/removido)
# Usa ctypes para chamar a função crypt da biblioteca C do sistema (libc)
def system_crypt(password, salt):
    try:
        # Tenta encontrar a libc do sistema
        libc_path = ctypes.util.find_library("c") or "libc.so.6"
        libc = ctypes.CDLL(libc_path)
        
        # Define assinatura: char *crypt(const char *key, const char *salt);
        libc.crypt.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
        libc.crypt.restype = ctypes.c_char_p
        
        b_password = password.encode('utf-8')
        b_salt = salt.encode('utf-8')
        
        # Chama a função nativa
        res = libc.crypt(b_password, b_salt)
        if res:
            return res.decode('utf-8')
    except Exception as e:
        print(f"Erro no crypt via ctypes: {e}")
    return None

# Função auxiliar para substituir o módulo 'spwd' (deprecated/removido)
# Lê diretamente o arquivo /etc/shadow
def get_shadow_hash(username):
    try:
        # Requer permissão de root para ler /etc/shadow
        with open('/etc/shadow', 'r') as f:
            for line in f:
                parts = line.strip().split(':')
                if parts[0] == username:
                    # O segundo campo é o hash da senha
                    return parts[1]
    except PermissionError:
        print("Erro: Sem permissão para ler /etc/shadow. Rode como root.")
    except Exception:
        pass
    return None

if not os.path.exists(HOST_KEY_FILE):
    key = paramiko.RSAKey.generate(2048)
    key.write_private_key_file(HOST_KEY_FILE)

HOST_KEY = paramiko.RSAKey(filename=HOST_KEY_FILE)

class Server(paramiko.ServerInterface):
    def __init__(self):
        self.event = threading.Event()
        self.width = 80
        self.height = 24
    
    def check_channel_request(self, kind, chanid):
        if kind == 'session':
            return paramiko.OPEN_SUCCEEDED
        return paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED
    
    def check_auth_password(self, username, password):
        # 1. Busca o hash do usuário no sistema
        stored_hash = get_shadow_hash(username)
        
        if not stored_hash:
            # Usuário não encontrado ou erro de leitura
            return paramiko.AUTH_FAILED
            
        if stored_hash in ['!', '*']:
            # Conta bloqueada no Linux
            return paramiko.AUTH_FAILED
            
        # 2. Verifica a senha usando a libc do sistema
        # O 'stored_hash' contém o salt (ex: $6$salt$hash), o crypt usa isso para saber como validar
        generated_hash = system_crypt(password, stored_hash)
        
        if generated_hash and generated_hash == stored_hash:
            return paramiko.AUTH_SUCCESSFUL

        return paramiko.AUTH_FAILED

    def get_allowed_auths(self, username):
        return 'password'

    def check_channel_shell_request(self, channel):
        self.event.set()
        return True

    def check_channel_pty_request(self, channel, term, width, height, pixelwidth, pixelheight, modes):
        self.width = width
        self.height = height
        return True

def set_winsize(fd, row, col):
    try:
        winsize = struct.pack("HHHH", row, col, 0, 0)
        fcntl.ioctl(fd, termios.TIOCSWINSZ, winsize)
    except:
        pass

def handle_client(client_sock):
    # OTIMIZAÇÃO: Desabilita o algoritmo de Nagle (TCP_NODELAY) para reduzir latência
    try:
        client_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    except Exception:
        pass

    transport = paramiko.Transport(client_sock)
    transport.add_server_key(HOST_KEY)
    server = Server()
    
    try:
        transport.start_server(server=server)
    except Exception as e:
        print(f"Erro handshake: {e}")
        return

    chan = transport.accept(20)
    if chan is None:
        return

    server.event.wait(10)
    if not server.event.is_set():
        chan.close()
        return
    
    # Detecta usuário e configura diretório home
    username = transport.get_username()
    home_dir = '/root'
    user_shell = '/bin/sh'
    
    try:
        if username:
            pw = pwd.getpwnam(username)
            home_dir = pw.pw_dir
            user_shell = pw.pw_shell
    except:
        pass

    master, slave = pty.openpty()
    set_winsize(master, server.height, server.width)

    p = os.fork()
    if p == 0: # Processo Filho (Shell)
        os.setsid()
        try:
            fcntl.ioctl(slave, termios.TIOCSCTTY, 0)
        except:
            pass

        os.dup2(slave, 0)
        os.dup2(slave, 1)
        os.dup2(slave, 2)
        
        if (master > 2): os.close(master)
        if (slave > 2): os.close(slave)

        # Mudar para o diretório Home do usuário
        try:
            os.chdir(home_dir)
        except:
            try:
                os.chdir('/')
            except:
                pass

        env = os.environ.copy()
        env['TERM'] = 'xterm-256color'
        env['HOME'] = home_dir
        env['LANG'] = 'C.UTF-8'
        env['USER'] = username if username else 'root'
        
        shell = user_shell
        if not shell or not os.path.exists(shell):
            if os.path.exists('/bin/bash'):
                shell = '/bin/bash'
            else:
                shell = '/bin/sh'
            
        os.execvpe(shell, [shell], env)
        
    else: # Processo Pai (Proxy)
        os.close(slave)
        try:
            while True:
                r, w, x = select.select([master, chan], [], [])
                
                if master in r:
                    data = os.read(master, 10240)
                    if not data: break
                    chan.send(data)
                
                if chan in r:
                    data = chan.recv(10240)
                    if not data: break
                    os.write(master, data)
                    
        except Exception:
            pass
        finally:
            chan.close()
            transport.close()
            try:
                os.kill(p, 9)
            except:
                pass

# --- INICIO ---
sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
try:
    sock.bind(('0.0.0.0', PORT))
    sock.listen(5)
    print(f"🔥 Cico SSH Server rodando na porta {PORT} (Otimizado)...")
    
    while True:
        client, addr = sock.accept()
        t = threading.Thread(target=handle_client, args=(client,))
        t.start()
except Exception as e:
    print(f"Erro fatal: {e}")