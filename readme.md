# Cico SSH Server

Um servidor SSH leve e otimizado escrito em Python puro, desenvolvido para funcionar de forma nativa com as credenciais do sistema Linux, superando limitações de bibliotecas modernas. Criei como uma alternativa simples para acessar meus containers proot via SSH.

## 🚀 Funcionalidades

- **Autenticação Nativa**: Usa as credenciais reais do sistema (`/etc/shadow`) via acesso direto à `libc` (compatível mesmo com Python 3.13+ onde `crypt` e `spwd` foram removidos).
- **Zero-Lag**: Otimização TCP (`TCP_NODELAY`) para uma experiência de terminal fluida.
- **Ambiente Real**: Carrega automaticamente o Shell (`/bin/bash` ou `/bin/sh`) e o diretório `HOME` do usuário logado.
- **Configurável**: Suporte a arquivo de configuração (`cico_sshd_config`) para definir porta e outras opções.
- **Portabilidade**: Pode ser rodado como script Python ou compilado como binário standalone.

## 🛠️ Instalação e Uso

### Requisitos

- Python 3.x
- Permissões de Root (necessário para ler `/etc/shadow` e autenticar usuários).
- Biblioteca `paramiko`:
  ```bash
  pip install paramiko
  ```

### Configuração

O servidor procura por um arquivo chamado `cico_sshd_config` no mesmo diretório. Exemplo:

```text
Port 3065
```

### Executando (Código Fonte)

Para iniciar o servidor usando o interpretador Python:

```bash
sudo python3 cico-ssh-server.py
```

O servidor iniciará na porta definida no arquivo de configuração (padrão **3065**).

### Usando o Binário Compilado

Se você possui a versão compilada (`cico-ssh-server`), ela não requer Python instalado na máquina alvo, apenas as bibliotecas padrão do sistema Linux:

```bash
sudo ./cico-ssh-server
```

## ⚙️ Compilação (Opcional)

Para transformar o script em um binário único (Linux), utilize o **PyInstaller**:

1. Instale o PyInstaller:
   ```bash
   pip install pyinstaller
   ```
2. Compile:
   ```bash
   pyinstaller --onefile --clean --name cico-ssh-server cico-ssh-server.py
   ```
3. O binário estará em `dist/cico-ssh-server`.

## 📝 Notas Técnicas

- **Host Key**: O servidor gera automaticamente uma chave RSA (`host.key`) na primeira execução.
- **Segurança**: O script acessa diretamente a memória protegida de senhas. **Sempre execute em ambiente controlado.**