# MeshTerm V1.0.1

Cliente MeshCore em modo texto, inspirado nos terminais BBS e Minitel, sem
ambiente gráfico, pensado para Raspberry Pi, computadores antigos e CRT.
A ligação USB utiliza o protocolo binário do firmware Companion USB através
da biblioteca oficial meshcore_py (não é um terminal de texto AT).

**V1.0.1:** a tecla F6 (ou opção 6 no menu principal) muda agora a cor
de todo o ecrã, incluindo o cabeçalho, linhas divisórias, estado e rodapé.
As funções de rádio, backups e histórico permanecem inalteradas.

## A primeira experiência não necessita de rádio

É necessário Python 3.10 ou superior. Extrair o ZIP e abrir um terminal
na pasta do projecto (MeshTerm ou MeshTerm_V1.0.1).

Linux / Raspberry Pi (Debian, Raspberry Pi OS):
```sh
python3 meshterm.py --demo
```

Windows (PowerShell ou Windows Terminal):
```powershell
python -m pip install windows-curses
python meshterm.py --demo
```

O idioma inicial é português (Portugal); usa L no menu principal para escolher
inglês, ou arranca com `--lang en`. Consulta também README_EN.md.

A simulação não usa USB, Wi-Fi ou LoRa. Pode enviar mensagens fictícias,
navegar nos contactos e verificar os ACK simulados.

## Ligar um rádio real

1. Heltec V3 (ou outro rádio suportado), com firmware **Companion USB
   / Serial**, configurado para a rede MeshCore local. O firmware
   Companion BLE não deve ser assumido compatível com esta interface.
   Flasher: https://flasher.meshcore.io/
2. Antes de alterar o firmware, salvaguardar a identidade e configuração
   do nó por um método suportado pelo firmware. Não apagar a flash
   apenas para experimentar o terminal.
3. Ligar a antena adequada antes de alimentar o rádio. Usar cabo USB de
   dados e fechar qualquer outro cliente que esteja a usar o mesmo rádio.
4. Instalar as dependências. Usar de preferência um ambiente virtual.

### Windows

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe meshterm.py --ports
.\.venv\Scripts\python.exe meshterm.py --port COM3
```

Trocar COM3 pela porta real; se não indicar --port, surge uma selecção.

### Linux / Raspberry Pi

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python meshterm.py --ports
.venv/bin/python meshterm.py --port /dev/ttyUSB0
```

Em Raspberry Pi OS, instalar os pacotes python3 e python3-venv se não
estiverem disponíveis. A porta pode ser /dev/ttyACM0. Se o sistema der
"Permission denied", confirmar primeiro o grupo que possui a porta
(`ls -l /dev/ttyUSB0`); em Debian/Raspberry Pi OS geralmente é dialout.
Se necessário, `sudo usermod -aG dialout "$USER"` e terminar/reabrir
a sessão. Evitar correr o programa como root.

O valor predefinido é 115200 baud. É possível especificar outro com --baud.

## Teclado e interface

- 1 (ou F1): canais configurados no rádio, incluindo Public se disponível.
- 2 (ou F2): contactos guardados e conversas privadas.
- 3 (ou F3): informação local, bateria em volts e parâmetros RF.
- 4 (ou F4): ajuda.
- 5 (ou F5): ler novamente contactos/canais/estado ou reconectar.
- 6 (ou F6): alternar âmbar, verde e branco.
- 7: criar ou juntar canal.
- 8: nova conversa / adicionar contacto.
- 9: backup e ferramentas (inclui restauro selectivo, RF e idioma).
- L no menu principal, ou 9 > 8: escolher idioma Português / English.
- N dentro das listas de canais/contactos: novo.
- K na lista de canais: mostrar a chave do canal selecionado (ESC oculta).
- 0 (ou F10): sair (S/N em português, Y/N em inglês; ambos S e Y são aceites).
- Setas e ENTER: escolher canal ou contacto.
- Num diálogo: escrever, BACKSPACE, Ctrl-U (limpar), ENTER (enviar).
- PgUp/PgDn e setas cima/baixo em conversa: consultar histórico.
- ESC: voltar ao menu ou à lista.

Em contactos, apenas nós tipo Chat conhecidos e inequívocos permitem
enviar privadas. Outros tipos ficam em leitura. O utilizador continua
a poder ver a lista de repetidores e sensores. A identificação de
privadas usa o prefixo de chave do protocolo, não o nome visível.

Por desenho, as mensagens não são enviadas automaticamente, não se
publicitam dados de sensores e não se altera frequência, potência,
região ou identidade. Canais e contactos são adicionados apenas mediante
confirmação explícita no menu. Não são sobrescritos nem eliminados.

A fila do Companion é consultada periodicamente. Em publicações, "Aceite
pelo radio" indica que o rádio aceitou o comando, não que os outros nós
receberam. Nas privadas, o ACK indica recepção confirmada; se expirar, não
há reenvio automático. Num erro de envio, o rascunho é preservado e não
há confirmação de entrega. O limite conservador é 140 bytes UTF-8,
não necessariamente 140 caracteres.

## Novidades V0.2 — gerir canais e iniciar conversas

A V0.1 foi validada pelo utilizador numa Heltec V3 real em Windows,
incluindo comunicação bidireccional privada com um T-Deck e ACK.

No menu principal escolhe **7**, ou **N** na lista de canais:

1. Criar/aderir a hashtag: escreve, por exemplo, #meshteste, ENTER e S.
   Noutro nó MeshCore, adiciona exactamente #meshteste; maiúsculas e
   minúsculas importam. Este tipo de canal não é privado.
2. Criar canal privado: escolhe um nome (sem #), ENTER e S. É gerada uma
   chave aleatória de 16 bytes, apresentada em hexadecimal apenas no
   ecrã local após a criação. No T-Deck, outro nó ou aplicação MeshCore,
   acrescenta um canal privado com o mesmo nome e a mesma chave.
3. Juntar a canal privado: introduz nome e chave de 32 caracteres hex,
   e confirma. A chave é mascarada durante a introdução.
4. Importar link: cola um link de convite oficial
   meshcore://channel/add?name=...&secret=... (não suporta region_scope).

A adição de um canal ocorre na primeira posição realmente vazia
(nome vazio e chave nula), depois de ler todas as posições do rádio.
A posição 0 (Public) nunca é sobrescrita; não há remoção ou edição de
canais nesta versão. Se existir o mesmo nome e a mesma chave, o canal
é reaberto sem escrita. Nome/chave em conflito, ausência de lugares,
ou respostas incertas são recusados. O programa confirma a escrita
voltando a ler a posição. Se houver erro/disconexão durante uma
escrita, usa F5 para confirmar o estado antes de repetir.

**8** no menu principal ou **N** na lista de contactos:

- Escolher contacto existente: abre uma nova conversa privada.
- Adicionar um Companion pelo nome e chave pública de 64 hex.
- Importar link meshcore://contact/add?name=...&public_key=...&type=1.
  O link de contacto deve ser de um Companion (tipo 1). Não são
  suportados ainda cartões assinados no formato antigo meshcore://HEX.
  Confirma a identidade/chave pública com o destinatário por um meio
  fiável; introduzir uma chave não autentica quem a forneceu.
- Os contactos novos ficam guardados no rádio. Sem rota conhecida
  começa em flood, de acordo com o funcionamento normal de MeshCore.
- Nenhuma destas operações envia uma mensagem automaticamente.

Em canais privados, a chave é comum ao grupo: não a partilhes
publicamente, nem incluas em capturas de ecrã. O MeshTerm não envia chaves em mensagens. A configuração fica
no rádio, excepto quando o utilizador pede expressamente um backup
(Menu 9), que inclui as chaves dos canais e opcionalmente a identidade. O código de gestão usa o protocolo Companion documentado:
https://github.com/meshcore-dev/MeshCore/blob/main/docs/companion_protocol.md
e https://github.com/meshcore-dev/MeshCore/blob/main/docs/qr_codes.md.

### Teste na Heltec e T-Deck

Fecha o MeshTerm V0.1. Extrai a nova versão para uma pasta separada.
As dependências são as mesmas. Liga a Heltec pela porta que já
funcionava (exemplo COM8):

```cmd
python meshterm.py --port COM8 --columns 80
```

Cria #meshteste na Heltec, adiciona o mesmo hashtag ao T-Deck e envia
uma mensagem de teste de cada lado. Depois experimenta um canal privado.
Não é preciso regravar o firmware.

## Novidades V0.3 — backups e ferramentas

V0.2 foi considerada estável no teste da bancada do utilizador. A V0.3
mantém as funcionalidades anteriores e acrescenta Menu 9.

1. **Backup sem chave de identidade:** exporta o nome, chave pública,
   frequência (kHz), largura de banda (Hz), SF, CR, potência TX, posição,
   opções de contacto/privacidade, canais (incluindo os segredos dos
   canais) e contactos. A identidade privada não é pedida ao firmware.
2. **Backup com identidade privada:** igual, mas pede a chave de 64 bytes
   ao firmware através de export_private_key, depois de confirmação.
   Se o firmware recusar, o programa não cria um backup incompleto
   rotulado como completo. Escolher a opção 1 nesse caso.
3. **Verificar ficheiro:** lê a estrutura de um JSON oficial, por exemplo
   o backup que acabaste de criar. Não escreve na Heltec.
4. **Guardar preferências:** guarda explicitamente as opções de cor,
   porta, baud, largura do terminal e modo ASCII em
   meshterm.settings.json, na pasta corrente. A linha de comandos
   continua a ter prioridade. Demo usa um ficheiro separado.
5. **Enviar anúncio directo:** depois de confirmação S/N, pede ao rádio
   um anúncio de um salto (não flood). Nunca transmite automaticamente.

### Ficheiros de backup

Por omissão são gravados na pasta `backups/` na pasta corrente (no modo demo,
`backups/demo/`). Podes escolher uma pasta diferente:

```cmd
python meshterm.py --port COM8 --columns 80 --backup-dir D:\MeshBackups
```

Nunca sobrescreve backups anteriores. Cria dois ficheiros com o nome do nó
e data/hora (até microssegundos):

- `meshcore_NOME_DATA_HORA.json`: formato da aplicação oficial
  MeshCore (nome, public_key, private_key opcional, radio_settings,
  position_settings, other_settings, auto_add_settings quando disponível,
  channels, contacts). O formato usa chaves em hexadecimal e unidades
  idênticas às do exportador compatível Meck. A lista de canais é compacta;
  as posições são locais ao rádio. Rotas de hash de 2 bytes podem ser
  preservadas; outras são exportadas como rota desconhecida no ficheiro
  portável, para não inventar um caminho.
- `meshcore_NOME_DATA_HORA.meshterm.json`: metadados complementares,
  com modelo, firmware, limites do dispositivo, posições originais dos
  canais, rotas completas, modo de repetição, modos de telemetria,
  multi-ACK, configuração de auto-add e tuning quando suportados pelo
  firmware. Não repete as chaves de canal ou identidade privada.
  Dados não acessíveis constam como indisponíveis (não são adivinhados).
  Este ficheiro não é destinado ao Import Config da aplicação oficial.

**ATENÇÃO:** o JSON portável é texto simples, não encriptado, mesmo na opção
1. Inclui os segredos de canal e as coordenadas conhecidas. A opção 2
inclui ainda a identidade privada, com a qual outro dispositivo pode
assumir a mesma identidade. Não anexar estes ficheiros a conversas, nem
partilhar em público. Guardar os backups numa localização protegida.
No Linux/Mac o programa cria ficheiros com permissões 0600; no Windows,
a privacidade depende das permissões da pasta de destino.

A exportação não altera a configuração do rádio. Não inclui o firmware
binário, memória flash completa, PIN Bluetooth, regiões, passwords de
repetidores ou histórico da aplicação. As opções adicionais suportadas
pelo firmware são documentadas no ficheiro complementar.

### Compatibilidade e restauro

O formato principal foi construído com referência ao normalizador de
backups oficiais e respectivo teste no projecto MeshCore Open, e ao
exportador compatível Meck:

- https://github.com/zjs81/meshcore-open/blob/dev/lib/services/backup_service.dart
- https://github.com/zjs81/meshcore-open/blob/dev/test/services/backup_service_test.dart
- https://github.com/pelgraine/Meck/blob/main/examples/companion_radio/MeckExport.h

O objectivo é que o JSON principal seja aceite pela opção Import Config
da aplicação MeshCore. Ainda não foi ensaiada a importação nessa
aplicação ou o restauro numa placa física. Em particular, não se deve
restaurar uma identidade clonada enquanto o rádio original com essa
identidade continuar na rede. Testar com um rádio de reserva ou numa
sessão controlada, com backup próprio anterior.

A verificação de estrutura continua a ser apenas de leitura. Desde a V0.4,
o restauro selectivo pode ser feito no próprio terminal (ver abaixo).
A primeira verificação pode ser feita sem rádio:

```cmd
python meshterm.py --inspect-backup "backups\ficheiro.json"
```

A verificação confirma campos e comprimentos básicos: não verifica uma
assinatura de integridade nem a correspondência criptográfica entre a
chave privada e a chave pública. Não imprime as chaves.

## CRT / modo texto

```sh
python3 meshterm.py --demo --columns 40 --theme green
python3 meshterm.py --demo --columns 80 --theme amber
python3 meshterm.py --demo --columns 40 --ascii
```

A aplicação precisa de pelo menos 40 x 20 células de terminal. Para
40 x 24 ou 80 x 25, ajustar o tamanho da janela/fonte ou o emulador.
O programa desenha dentro da largura seleccionada, não altera a
resolução de vídeo. A cor exacta depende da paleta do terminal e do CRT.

Isto é um cliente em Python para um anfitrião com terminal compatível
com curses; **não é directamente software Videotex nem um driver DIN
para Minitel físico**. Essa ligação pode ser desenvolvida depois,
mantendo o adaptador MeshCore.

## Novidades V0.4 — restauro selectivo, RF e histórico

A V0.3 criou um backup sem problemas na Heltec V3 do utilizador. Mantém
essa versão e extrai este ZIP numa pasta nova. No Windows, se já tens
as dependências instaladas no Python global:

```cmd
python meshterm.py --port COM8 --columns 80
```

### 9 > 6 — Restauro selectivo

1. Escolhe o JSON principal (não o ficheiro .meshterm.json). Se acabaste de
   criar um backup, o caminho fica preenchido. Ctrl-U limpa o campo.
2. Usa 1 a 5 para escolher as secções: parâmetros RF, nome, localização,
   canais e contactos. Nenhuma vem seleccionada por defeito.
3. ENTER e S confirmam. O programa lê novamente o rádio, valida o plano
   completo e cria um backup de segurança antes da primeira alteração.
   O backup inclui chaves de canais, mas não a chave privada de identidade.
4. Adiciona canais e contactos novos, confirma as escritas por releitura
   e apresenta o resultado. Reaplicar os mesmos dados não duplica entradas.

Entradas existentes são preservadas; um conflito de canal ou falta de
espaço recusa o plano antes de escrever. O slot público 0 nunca é
sobrescrito e as rotas aprendidas dos novos contactos não são copiadas
de outra placa. O programa **não importa a identidade privada**, nem
apaga/substitui canais ou contactos; auto-add, tuning, telemetria e demais
definições avançadas ainda não são restauradas. Não é uma clonagem integral.

Se a placa se desligar ou rejeitar uma escrita a meio, pode haver uma
alteração parcial. Não se tenta um rollback automático; o caminho do
backup de segurança é mostrado e F5 relê o rádio. Para regressar a uma
configuração RF anterior podes seleccionar RF nesse backup.

### 9 > 7 — Configuração RF

Mostra frequência (MHz), largura de banda (kHz), SF, CR e potência TX
(dBm) actuais. Usa setas ou ENTER para avançar campos, Ctrl-U para
limpar, e ENTER no último campo para rever. Aceita ponto ou vírgula nos
campos decimais. Só escreve após confirmação S, guardando a configuração
anterior. O programa valida limites numéricos e a potência máxima indicada
pela placa e bloqueia a passagem entre as famílias 433 e 868/915 MHz.
Estes limites não garantem compatibilidade com toda a variante de hardware
nem conformidade legal. Mantém os parâmetros da tua rede e região;
mudá-los pode impedir a comunicação com os outros nós.

### Histórico local

Por defeito, as últimas 200 mensagens de cada conversa ficam numa base
SQLite local `meshterm_history.sqlite3`, na pasta de execução. O arquivo
é separado por identidade pública do rádio; canais são identificados pelo
nome/chave em hash, não pelo número de slot. Privadas usam o prefixo de
chave reportado pelo protocolo. O estado de ACK também é guardado e
mensagens pendentes de uma sessão anterior não são dadas como entregues.
Não há reenvio automático. Os textos são armazenados **sem encriptação**;
protege o arquivo. Não é incluído nos backups oficiais, nem contém as
chaves privadas/PSKs. O estado de leitura e os rascunhos continuam na RAM.

```cmd
python meshterm.py --port COM8 --no-history
python meshterm.py --port COM8 --history-file "C:\Codex\meshterm_history.sqlite3"
```

A primeira opção evita carregar/guardar mensagens, sem apagar um arquivo
anterior. A segunda permite partilhar o mesmo histórico entre versões
que suportem esta estrutura. Em --demo, o histórico está desactivado por
defeito; quando indicado --history-file, usa um nome com prefixo demo_.

## Novidades V1.0 — português e inglês

A versão 1.0 finaliza a primeira geração do MeshTerm, mantendo as funções
da V0.4 e o estilo BBS/Minitel.

- **L** no menu principal ou **9 > 8** abre o selector de idioma.
- 1: Português (pt-PT); 2: English (en). O idioma muda imediatamente;
  a selecção grava apenas a preferência de idioma, sem alterar outras
  preferências, dados ou configuração do rádio.
- A opção `--lang en` ou `--lang pt-PT` substitui a preferência para a
  sessão actual. O menu guarda a sua escolha para o arranque seguinte.
  O modo demo mantém preferências separadas, como antes.

```cmd
python meshterm.py --port COM8 --columns 80 --lang en
```

### Editor da tabela de idiomas

`languages.tsv` contém uma linha para cada texto da interface, com cabeçalho
`pt-PT<TAB>en`. É um ficheiro UTF-8 separado por caracteres TAB reais,
não por espaços. A coluna portuguesa contém a chave de pesquisa e o texto
predefinido; a segunda contém a tradução. Exemplo (TAB entre colunas):

```tsv
pt-PT	en
MENU PRINCIPAL	MAIN MENU
ACK recebido	ACK received
Mensagem [{0}/{1} B]	Message [{0}/{1} B]
```

O módulo `language.py` aponta para a coluna do idioma activo e é chamado
por `tr(...)`. Mantém as chaves da primeira coluna, os placeholders
`{0}`, `{1}` e os TAB; a tradução pode reordenar os placeholders, mas
não remover ou acrescentar nenhum. `\n` representa uma mudança de linha.
Se a tradução não existir, for inválida ou o ficheiro faltar, usa-se
português. Em caso de ficheiro ausente, o selector continua operacional
em português e indica o problema ao tentar seleccionar inglês.
A tabela é lida do directório do script, independentemente do directório
de execução. Reinicia o programa depois de editar a tabela.

Nomes reais de nós/canais, textos das mensagens, chaves e campos JSON
não são traduzidos. Os estados de entrega continuam armazenados no
formato da V0.4 e são traduzidos na apresentação, incluindo o histórico
preexistente. Mensagens de erro produzidas pelo sistema operativo ou por
bibliotecas externas podem permanecer no idioma original.

### O mesmo programa em Linux/Raspberry Pi

Não é necessário portar o código. Instala Python 3.10+ e as dependências
num ambiente virtual. O `requirements.txt` instala windows-curses apenas
no Windows; em Linux usa a biblioteca curses do Python.

Em Debian, Ubuntu ou Raspberry Pi OS:

```sh
sudo apt install python3 python3-venv
cd MeshTerm  # ou MeshTerm_V1.0.1 se usares o ZIP da Release
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python meshterm.py --ports
.venv/bin/python meshterm.py --port /dev/ttyUSB0 --columns 80
```

A porta pode ser /dev/ttyACM0. Se o acesso for negado, em sistemas Debian
normalmente é necessário pertencer ao grupo dialout
(`sudo usermod -aG dialout "$USER"` e terminar/reabrir sessão).
Não é preciso executar como root. O modo demo corre sem instalar
meshcore: `python3 meshterm.py --demo --lang en`.
Se copiares preferências de Windows, indica a porta Linux explicitamente
para não reutilizar COM8. O histórico e as preferências continuam no
directório de execução, salvo caminho indicado por opção.

Em sistemas antigos com Python anterior a 3.10 é necessário instalar
uma versão compatível de Python; não prometemos suporte a todas as
distribuições ou arquitecturas antigas.

## Validação V1.0 / V1.0.1

- Python 3.12 em Linux.
- Testes unitários da recepção, limites UTF-8, identificação de contactos,
  mudança de identidade e ACK/timeout.
- Teste de integração em pseudo-terminal Linux com a biblioteca real
  meshcore 2.3.25: handshake, leitura de configuração/contactos/canais,
  bateria, RX público/privado, TX público/privado, ACK.
- Interface exercitada automaticamente em terminal emulado 40x24 e 80x25:
  menu, abertura de canais, envio, contactos, privada, ACK e saída.
- V0.2: nove testes automatizados, incluindo escrita de canais e de um
  contacto, leitura de confirmação e recusa de conflitos/slots ocupados
  com a biblioteca real em pseudo-terminal. A V0.1 teve teste físico pelo
  utilizador em Windows; as funcionalidades novas ainda não foram
  testadas nessa altura numa Heltec física. O utilizador declarou a V0.2 estável.
- V0.3: onze testes automatizados, incluindo o formato/unidades, exclusão
  e inclusão explícita da chave privada, bloqueio de exportação pelo
  firmware, consulta de auto-add/tuning, snapshots e verificação de JSON.
  Teste da interface nos modos 40×24 e 80×25, incluindo backups,
  preferências, anúncio e menus V0.2.
- V0.4: treze testes automatizados, incluindo restauro RF/nome/localização/contactos na porta emulada, recusa de conflitos antes de escrever, backup de segurança, merges e histórico persistente. Teste de interface em 40x24 e 80x25. A V0.4 ainda não foi ensaiada numa Heltec física.
- V1.0: 17 testes automáticos em Linux, incluindo catálogo completo, fallback
  de idioma, persistência de preferências e histórico compatível. Testes
  da interface PT/EN nos modos 40×24 e 80×25. Não houve novo ensaio físico
  nesta versão, nem ensaio em Windows ou num Raspberry Pi real.
- V1.0.1: quatro testes de regressão do tema, incluindo modo monocromático
  e paletas limitadas; teste PTY da cor de todo o ecrã em 40×24 e 80×25.
  Falta confirmar a cor no Windows na bancada do utilizador.
- Não implementa ainda login em repetidores/rooms, cartões de
  contactos assinados antigos, edição/remoção, bloqueios, configurações avançadas, telemetria, BLE ou TCP.
- Não é recomendada a execução simultânea com outro cliente conectado
  ao rádio, pois a leitura da fila de mensagens é consumptiva.

Testes incluídos:
```sh
python -m unittest discover -s tests -v
```
O teste de integração PTY só se executa em Linux com a dependência instalada.
Teste de interface opcional (Linux): instalar pexpect e pyte, depois
`python tests/ui_smoke.py`, `python tests/ui_backup.py`, `python tests/ui_restore.py`
`python tests/ui_language.py` e `python tests/ui_theme.py`.

## Próximas fases

1. V0.1: comunicação USB e privadas na Heltec física (validado).
2. V0.2: criação/adesão a canais e adição de contactos (validado pelo utilizador).
3. V0.3: backups, preferências e anúncio manual.
4. V0.4: restauro controlado, configuração RF e histórico persistente.
5. V1.0: interface bilingue e portabilidade confirmada em Linux.
6. Eventual próxima geração: telemetria e pesquisa.
7. Variante Raspberry Pi ligada a TV CRT / terminal físico Minitel.

Referência API: https://github.com/meshcore-dev/meshcore_py
