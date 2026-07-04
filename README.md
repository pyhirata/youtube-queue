# YouTube Queue Organizer

Organiza automaticamente uma playlist do YouTube por **Categoria → Idioma (PT → EN) → Canal → Data de publicação**.

---

## Como funciona

1. Você adiciona vídeos a uma playlist customizada do YouTube (substitui o Watch Later)
2. Roda o script quando quiser reorganizar
3. Canais novos recebem uma **sugestão automática** de categoria e idioma — você confirma ou corrige
4. O mapeamento Canal → {Categoria, Idioma} é salvo em `channels.json` e **nunca mais perguntado**
5. A playlist é reordenada automaticamente no YouTube, ficando sincronizada em todos os dispositivos

---

## Ordem de classificação

| Prioridade | Critério               |
|------------|------------------------|
| 1ª         | Categoria (configurável) |
| 2ª         | Idioma: PT antes de EN |
| 3ª         | Nome do canal (A→Z)    |
| 4ª         | Data de publicação     |

**Categorias padrão (em ordem de prioridade):**
1. Comida
2. Cinema
3. Business
4. Café
5. Variados
6. Tecnologia

A ordem e as categorias são totalmente configuráveis via `config.json` — veja a seção [Configurando categorias](#configurando-categorias).

---

## Pré-requisitos

- Python 3.10 ou superior
- Conta Google com acesso à YouTube Data API v3

---

## Instalação

```bash
# 1. Clone ou descompacte os arquivos em uma pasta
cd youtube-queue

# 2. Instale as dependências
pip install -r requirements.txt
```

---

## Configuração das credenciais OAuth (única vez)

### 1. Criar projeto no Google Cloud Console

1. Acesse [console.cloud.google.com](https://console.cloud.google.com)
2. Crie um novo projeto (ex.: `youtube-queue`)
3. No menu lateral: **APIs e Serviços → Biblioteca**
4. Busque e ative **YouTube Data API v3**

### 2. Criar credenciais OAuth

1. Vá em **APIs e Serviços → Credenciais**
2. Clique em **Criar credenciais → ID do cliente OAuth**
3. Tipo de aplicativo: **Aplicativo de computador**
4. Nome: qualquer (ex.: `youtube-queue`)
5. Clique em **Criar**
6. Faça o download do JSON gerado
7. **Renomeie o arquivo para `client_secrets.json`**
8. Coloque-o na mesma pasta do script

### 3. Configurar tela de consentimento (se necessário)

Se o Google pedir para configurar a tela de consentimento:
1. Vá em **APIs e Serviços → Tela de consentimento OAuth**
2. Tipo: **Externo**
3. Preencha nome do app e e-mail de suporte
4. Na seção **Usuários de teste**, adicione o seu e-mail do Google
5. Salve

---

## Primeira execução

```bash
python main.py
```

Na primeira vez o script irá:

1. Abrir o navegador para autenticação OAuth — faça login com sua conta Google
2. Pedir o **ID da playlist** (encontrado na URL: `youtube.com/playlist?list=`**`ESTE_TRECHO`**)
3. Gerar o `config.json` com categorias e palavras-chave padrão já preenchidas
4. Para cada canal novo na playlist, mostrar sugestão e aguardar confirmação

A partir da segunda execução, apenas canais inéditos serão perguntados.

---

## Estrutura dos arquivos

```
youtube-queue/
├── main.py              # Script principal
├── test_main.py         # Testes automatizados
├── requirements.txt     # Dependências Python
├── client_secrets.json  # Credenciais OAuth (você baixa do Google)
├── channels.json        # Mapeamento Canal → Categoria/Idioma (gerado automaticamente)
├── config.json          # Configurações: playlist, categorias e palavras-chave
└── token.json           # Token de acesso salvo (gerado automaticamente)
```

> **Nunca compartilhe** `client_secrets.json` e `token.json`. Adicione-os ao `.gitignore` se usar Git.

---

## Configurando categorias

As categorias e suas prioridades ficam no `config.json`, sem necessidade de alterar o código.

### Mudar a prioridade

Reordene os itens em `category_order` — o primeiro da lista tem maior prioridade:

```json
"category_order": [
  "Tecnologia",
  "Business",
  "Comida",
  "Cinema",
  "Café",
  "Variados"
]
```

### Adicionar uma nova categoria

1. Adicione o nome na posição desejada em `category_order`
2. Adicione as palavras-chave correspondentes em `category_keywords`

```json
"category_order": ["Comida", "Cinema", "Música", "Business", "Café", "Variados", "Tecnologia"],

"category_keywords": {
  "Música": ["music", "concert", "album", "band", "músico", "show", "banda"]
}
```

> A última categoria da lista é usada como **fallback** quando nenhuma palavra-chave corresponde, portanto mantenha uma categoria genérica (como "Variados") no final.

### Editar palavras-chave de uma categoria existente

Adicione ou remova termos da lista correspondente em `category_keywords`. As palavras-chave são comparadas ao nome do canal + título do vídeo (case-insensitive).

> **Atenção:** ao renomear uma categoria em `category_order`, lembre-se de atualizar também os canais em `channels.json` que usavam o nome antigo.

---

## Editando classificações de canais manualmente

O arquivo `channels.json` é legível e editável. Exemplo:

```json
{
  "UCxxxxxxxxxxxxxxxxxxxxxx": {
    "name": "Babish Culinary Universe",
    "category": "Comida",
    "language": "en"
  },
  "UCyyyyyyyyyyyyyyyyyyyyyyyy": {
    "name": "Pirula",
    "category": "Tecnologia",
    "language": "pt"
  }
}
```

Os valores válidos para `category` são os definidos em `category_order` no `config.json`.  
Valores válidos para `language`: `pt`, `en`

---

## Rodando os testes

O projeto inclui uma suíte de 56 testes automatizados que cobre todas as funções do script. Rode sempre que alterar ou adicionar funções ao `main.py`.

```bash
# Rodar todos os testes
pytest test_main.py -v

# Saída compacta (só falhas)
pytest test_main.py -v --tb=short

# Rodar apenas um grupo específico
pytest test_main.py -v -k TestSuggestCategory
pytest test_main.py -v -k TestSortKey
pytest test_main.py -v -k TestDetectLanguage
```

### O que é testado

| Grupo de testes          | O que cobre                                                              |
|--------------------------|--------------------------------------------------------------------------|
| `TestDetectLanguage`     | Prioridade API → langdetect → padrão; todas as variantes de código PT/EN |
| `TestSuggestCategory`    | Matches por canal, por título, score mais alto, fallback, case-insensitive |
| `TestSortKey`            | Índice de categoria, PT antes de EN, ordem por canal e data              |
| `TestSortIntegration`    | Ordenação completa de uma lista mista de vídeos                          |
| `TestOrdersMatch`        | Comparação de ordem atual vs. desejada                                   |
| `TestLoadConfig`         | Leitura, migração de config antigo, validação de erros                   |
| `TestLoadSaveChannels`   | Leitura, escrita e preservação de unicode                                |
| `TestGetPlaylistItems`   | Paginação da API (página única e múltiplas páginas)                      |
| `TestGetVideoDetails`    | Batching em lotes de 50, indexação por ID                                |
| `TestReorderPlaylist`    | Chamadas de delete/insert, ordem correta, tolerância a erros HTTP        |

Os testes **não fazem chamadas reais à API do YouTube** — todas as interações de rede são simuladas via mocks.

---

## Notas sobre cota da API do YouTube

A API do YouTube tem um limite diário de **10.000 unidades de cota**.

| Operação    | Custo por vídeo |
|-------------|-----------------|
| Leitura     | ~1 unidade      |
| Reordenação | ~100 unidades   |

Para uma playlist de **50 vídeos**: ~5.000 unidades (seguro).  
Para uma playlist de **100 vídeos**: ~10.000 unidades (no limite — evite rodar mais de uma vez por dia).

Se a cota for excedida, o script exibirá um erro HTTP 403. A cota é reiniciada à meia-noite (horário do Pacífico).

---

## Problemas comuns

| Erro | Solução |
|------|---------|
| `client_secrets.json não encontrado` | Baixe as credenciais OAuth e renomeie o arquivo |
| `HTTP 403 quotaExceeded` | Aguarde a cota reiniciar (meia-noite PT) |
| `HTTP 404` ao reordenar | O vídeo foi removido da playlist durante a execução — rode novamente |
| Idioma detectado incorretamente | Edite `channels.json` manualmente e altere o campo `language` |
| Categoria inválida em `channels.json` | O canal vai para o final da lista; corrija o campo `category` para um valor presente em `category_order` |
