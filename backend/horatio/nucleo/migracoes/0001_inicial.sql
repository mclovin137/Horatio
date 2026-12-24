-- Esquema inicial do Horatio. `usuario_id` é o e-mail da pessoa no Ariel.

-- `mensagens.criada_em` usa clock_timestamp() (e não now(), que é fixo dentro da transação)
-- para que duas mensagens gravadas na mesma transação fiquem em ordem.
CREATE TABLE conversas (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    usuario_id text NOT NULL,
    titulo text,
    status text NOT NULL DEFAULT 'aberta' CHECK (status IN ('aberta', 'escalada', 'resolvida')),
    criada_em timestamptz NOT NULL DEFAULT now(),
    atualizada_em timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX conversas_por_usuario ON conversas (usuario_id, atualizada_em DESC);

CREATE TABLE mensagens (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conversa_id uuid NOT NULL REFERENCES conversas(id),
    papel text NOT NULL CHECK (papel IN ('cliente', 'assistente')),
    conteudo text NOT NULL,
    message_id text UNIQUE,
    criada_em timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX mensagens_por_conversa ON mensagens (conversa_id, criada_em);

-- Só o job de eval vive sem Conversa. Canal nulo quer dizer "o canal da Conversa do job".
CREATE TABLE fila_de_jobs (
    id bigserial PRIMARY KEY,
    tipo text NOT NULL CHECK (tipo IN ('mensagem', 'eval', 'resposta_do_chamado')),
    conversa_id uuid REFERENCES conversas(id),
    message_id text UNIQUE,
    canal text,
    payload jsonb NOT NULL DEFAULT '{}',
    status text NOT NULL DEFAULT 'pendente'
        CHECK (status IN ('pendente', 'processando', 'concluido', 'erro')),
    tentativas int NOT NULL DEFAULT 0,
    criado_em timestamptz NOT NULL DEFAULT now(),
    iniciado_em timestamptz,
    concluido_em timestamptz,
    erro text,
    CHECK (tipo = 'eval' OR conversa_id IS NOT NULL),
    CHECK (canal IS NOT NULL OR conversa_id IS NOT NULL)
);
CREATE INDEX fila_de_jobs_pendentes ON fila_de_jobs (id) WHERE status = 'pendente';
CREATE INDEX fila_de_jobs_por_conversa ON fila_de_jobs (conversa_id, id)
    WHERE status IN ('pendente', 'processando');

-- Os chamados ficam aqui; o Ariel não sabe deles. `embarque_id` é o id do embarque no Ariel.
CREATE TABLE chamados (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conversa_id uuid NOT NULL REFERENCES conversas(id),
    usuario_id text NOT NULL,
    embarque_id bigint,
    resumo text NOT NULL,
    categoria text NOT NULL,
    prioridade text NOT NULL,
    status text NOT NULL DEFAULT 'aberto' CHECK (status IN ('aberto', 'resolvido')),
    resposta text,
    respondido_por text,
    criado_em timestamptz NOT NULL DEFAULT now(),
    resolvido_em timestamptz,
    CHECK ((status = 'resolvido') = (resposta IS NOT NULL AND resolvido_em IS NOT NULL))
);
-- O modelo pode pedir o mesmo chamado várias vezes: o banco aceita um só em aberto por embarque
-- (ou sem embarque) em cada Conversa.
CREATE UNIQUE INDEX um_chamado_aberto_por_assunto
    ON chamados (conversa_id, coalesce(embarque_id, 0)) WHERE status = 'aberto';
CREATE INDEX chamados_por_data ON chamados (criado_em DESC);

-- `id` é o sha256 do token e `ariel_cookie` vai cifrado: quem lê o banco não se passa por ninguém.
CREATE TABLE sessoes (
    id text PRIMARY KEY,
    email text NOT NULL,
    papel text NOT NULL CHECK (papel IN ('CLIENTE', 'OPERADOR')),
    ariel_cookie text NOT NULL,
    criada_em timestamptz NOT NULL DEFAULT now(),
    expira_em timestamptz NOT NULL,
    ip text NOT NULL,
    user_agent text NOT NULL DEFAULT ''
);
CREATE INDEX sessoes_por_expiracao ON sessoes (expira_em);

-- O limite de tentativas mora aqui, e não na memória do processo, para valer igual com
-- várias réplicas da api.
CREATE TABLE tentativas_de_login (
    id bigserial PRIMARY KEY,
    email text NOT NULL,
    ip text NOT NULL,
    sucesso boolean NOT NULL,
    momento timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX tentativas_por_ip ON tentativas_de_login (ip, momento);
CREATE INDEX tentativas_por_email ON tentativas_de_login (email, momento);
CREATE INDEX sucessos_por_email_e_ip ON tentativas_de_login (email, ip, momento) WHERE sucesso;

-- Cada rodada de um eval: a completa, gravada pelo CLI, e a amostra ao vivo, gravada caso a
-- caso pelo worker (ver docs/adr/0009).
CREATE TABLE execucoes_de_eval (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    eval text NOT NULL CHECK (eval IN ('rag', 'agente', 'juiz')),
    modo text NOT NULL CHECK (modo IN ('completa', 'amostra')),
    status text NOT NULL DEFAULT 'pendente'
        CHECK (status IN ('pendente', 'rodando', 'concluida', 'erro')),
    contexto jsonb NOT NULL DEFAULT '{}',
    resumo jsonb,
    casos jsonb NOT NULL DEFAULT '[]',
    erro text,
    criada_em timestamptz NOT NULL DEFAULT now(),
    iniciada_em timestamptz,
    concluida_em timestamptz
);
CREATE INDEX execucoes_de_eval_recentes ON execucoes_de_eval (eval, criada_em DESC);
-- No máximo uma amostra em andamento, garantido pelo banco.
CREATE UNIQUE INDEX uma_amostra_por_vez ON execucoes_de_eval (modo)
    WHERE modo = 'amostra' AND status IN ('pendente', 'rodando');

-- Trechos já encontrados para uma pergunta. A chave é um hash: a pergunta não é gravada aqui.
CREATE TABLE cache_da_busca (
    chave text PRIMARY KEY,
    trechos jsonb NOT NULL,
    vence_em timestamptz NOT NULL
);
CREATE INDEX cache_da_busca_vence ON cache_da_busca (vence_em);

-- O que aconteceu em cada resposta do chatbot, sem nenhum texto da Conversa: números, motivos,
-- nomes de documentos e versões. `turno` é o `message_id` da pergunta.
CREATE TABLE sinais_do_turno (
    mensagem_id uuid PRIMARY KEY REFERENCES mensagens(id) ON DELETE CASCADE,
    turno text NOT NULL,
    intencao text,
    desfecho text,
    bloqueio text,
    escalada_por text,
    reprovacoes int NOT NULL DEFAULT 0,
    motivo_da_reprovacao text,
    acoes text[] NOT NULL DEFAULT '{}',
    -- Nulos quando o turno não passou pela busca do caminho da dúvida.
    trechos int,
    documentos text[],
    melhor_nota double precision,
    -- Nulos com o cache desligado.
    buscas int,
    acertos_do_cache int,
    duracao_ms int NOT NULL,
    -- Até o primeiro texto da resposta; nulo quando ela é fixa.
    primeiro_token_ms int,
    tokens_entrada int,
    tokens_saida int,
    -- Com o que a resposta foi feita: modelos, prompts, regras e coleção do índice.
    versoes jsonb NOT NULL DEFAULT '{}',
    ajudou boolean,
    criado_em timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX sinais_por_data ON sinais_do_turno (criado_em DESC);

-- O que sustentou a resposta, para o painel de validação: os trechos com a nota e a posição, e cada
-- Ação com o que recebeu e devolveu. Tem dado da Conversa: some com ela e no prazo da revisão.
CREATE TABLE detalhes_do_turno (
    mensagem_id uuid PRIMARY KEY REFERENCES sinais_do_turno(mensagem_id) ON DELETE CASCADE,
    trechos jsonb NOT NULL DEFAULT '[]',
    chamadas jsonb NOT NULL DEFAULT '[]'
);

-- O julgamento de uma pessoa sobre uma resposta real. O texto aqui já foi conferido por ela, e a
-- linha é apagada em `apaga_em`.
CREATE TABLE revisoes_de_eval (
    mensagem_id uuid PRIMARY KEY REFERENCES sinais_do_turno(mensagem_id) ON DELETE CASCADE,
    veredito text NOT NULL CHECK (veredito IN ('aprovada', 'reprovada', 'descartada')),
    pergunta text,
    resposta text,
    critica text,
    documento text,
    resposta_certa text,
    revisada_em timestamptz NOT NULL DEFAULT now(),
    apaga_em timestamptz NOT NULL,
    CHECK (veredito = 'descartada' OR (pergunta <> '' AND resposta <> '' AND critica <> '')),
    CHECK ((documento IS NULL) = (resposta_certa IS NULL))
);
CREATE INDEX revisoes_por_vencimento ON revisoes_de_eval (apaga_em);

-- A resposta que o Guardrail de saída reprovou duas vezes e o Cliente não recebeu. Tem texto da
-- Conversa: some com ela e no prazo da revisão.
CREATE TABLE respostas_reprovadas (
    mensagem_id uuid PRIMARY KEY REFERENCES sinais_do_turno(mensagem_id) ON DELETE CASCADE,
    resposta text NOT NULL
);
