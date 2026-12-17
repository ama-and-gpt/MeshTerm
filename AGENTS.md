# MeshTerm — orientações de desenvolvimento

O utilizador prefere discutir a arquitectura e fazer ensaios reais na bancada,
mantendo a estabilidade de cada versão.

- Base V0.3: Python 3.10+, curses, firmware MeshCore Companion USB,
  meshcore 2.3.25, 115200 baud.
- Preservar modo --demo sem dependência da biblioteca MeshCore; não emite RF.
- Preservar navegação estilo BBS/Minitel, larguras 40 e 80 colunas,
  português de Portugal e funcionamento apenas por teclado.
- Não mudar definições RF, chaves, identidade, contactos ou canais do
  rádio sem pedido explícito. Nunca enviar mensagens automaticamente.
- Usar ACK real como confirmação de privada; aceitação do comando
  de canal não é confirmação de entrega.
- Serializar os comandos, incluindo a leitura da fila, para evitar
  corridas na porta série. Tratar desconexões e erros.
- Sanitizar texto recebido; não executar sequências de controlo remotas.
- Manter testes existentes; para mudanças executar:
  python -m unittest discover -s tests -v
- Testar modo demo em 40x24 e 80x25. A V0.1 foi validada pelo utilizador em Heltec V3/COM8 e T-Deck. A prova de integração PTY não substitui
  um ensaio com hardware real. Declarar o que foi ou não verificado.
- Documentar mudanças e incrementar a versão sem quebrar uma versão
  que já tenha sido validada na bancada.

- V0.2: criação/adesão hashtag, privada e link, adição de Companion por
  chave pública/link. Preservar a leitura de todos os slots e a validação
  de posição vazia antes de escrever. Nunca sobrepor slot 0, contactos
  existentes ou canais ocupados. Chaves privadas nunca devem ser
  gravadas em logs ou enviadas em mensagens. Só gravar num backup local
  quando solicitado explicitamente pelo utilizador, com aviso claro.
- Usar o firmware reportado (max_channels), não um limite fixo.

- Preservar compatibilidade do JSON de backup oficial e as unidades kHz/Hz.
- Ler a configuração, contactos e slots frescos; se leitura essencial falhar,
  não exportar como se estivesse completa. Permitir backup sem identidade.
- Não enviar backups para a rede, revelar chaves no terminal ou restaurar
  automaticamente. O modo demo gera apenas arquivos fictícios numa pasta
  separada. A V0.3 foi testada em protocolo PTY, não na Heltec real.
- V0.4: restauro selectivo e configuração RF exigem confirmação explícita,
  planeamento com leituras frescas e backup local prévio a qualquer escrita.
  Não substituir contactos/canais, nem importar a identidade privada.
  Confirmar a configuração na releitura; em falhas, admitir alterações
  parciais. O histórico SQLite não inclui segredos de canal nem identidade
  privada; separar por identidade do rádio e hash do canal.
- V1.0: catálogo UTF-8 languages.tsv (pt-PT e en) e módulo language.py.
  Usar tr() explicitamente para mensagens próprias da interface; não
  traduzir conteúdo recebido, chaves, nomes reais ou campos do protocolo.
  Conservar estados do histórico no formato V0.4 e traduzir ao mostrar.
  Não quebrar a preferência antiga, nem modificar outras opções ao
  guardar apenas a língua. Preservar funcionamento em Windows e Linux.

## Repository maintenance
- Do not commit any backup JSON, channel secrets, identities, SQLite history,
  user logs, local settings or credentials. The broad JSON ignore is intentional.
  Only explicitly add synthetic test fixtures after checking their contents.
- v0.1–v1.0 are reconstructed release snapshots; keep their tags unchanged.
- The V1.0 program source is unchanged in the repository-preparation commit.

- V1.0.1: never reuse a colour pair across themes when enough pairs exist.
  Apply the theme to text and background and invalidate the physical screen
  on every switch; preserve highlight attributes and monochrome fallback.
  Run python tests/ui_theme.py on Linux as a colour regression check.
