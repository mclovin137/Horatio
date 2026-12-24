// Conversas simultâneas pela API do frontend, do envio até a resposta gravada.
// O tempo até o primeiro texto é medido pelo worker e aparece em /atendente/revisao.
// Uso: k6 run -e EMAIL=... -e SENHA=... [-e SITE=...] [-e USUARIOS=5] [-e LIMITE_MS=10000] carga/conversa.js
import http from 'k6/http';
import { check, sleep } from 'k6';
import { Trend } from 'k6/metrics';
import { uuidv4 } from 'https://jslib.k6.io/k6-utils/1.4.0/index.js';

const SITE = __ENV.SITE || 'http://localhost:3000';
const JSON_ = { 'Content-Type': 'application/json', Origin: SITE };
const PERGUNTAS = [
  'Qual o prazo para reclamar de avaria?',
  'Quais são os meus embarques?',
  'Quanto custa a reentrega?',
  'A coleta funciona no sábado?',
];
const resposta = new Trend('ate_a_resposta', true);

export const options = {
  scenarios: { conversas: { executor: 'constant-vus', vus: Number(__ENV.USUARIOS || 5), duration: __ENV.DURACAO || '1m' } },
  thresholds: {
    ate_a_resposta: [`p(95)<${__ENV.LIMITE_MS || 10000}`],
    checks: ['rate>0.99'],
  },
};

// Um login só: o limite de tentativas bloquearia um por usuário simulado.
export function setup() {
  const r = http.post(`${SITE}/api/acesso/entrar`, JSON.stringify({ email: __ENV.EMAIL, senha: __ENV.SENHA }), { headers: JSON_ });
  if (r.status !== 200) throw new Error(`login respondeu ${r.status}`);
  return r.headers['Set-Cookie'].split(';')[0];
}

export default function (cookie) {
  const opcoes = { headers: { ...JSON_, Cookie: cookie } };
  const conversa = http.post(`${SITE}/api/conversas`, '{}', opcoes).json('id');
  const rota = `${SITE}/api/conversas/${conversa}/mensagens`;
  const inicio = Date.now();
  const envio = http.post(rota, JSON.stringify({ message_id: uuidv4(), conteudo: PERGUNTAS[__ITER % PERGUNTAS.length] }), opcoes);
  check(envio, { 'mensagem aceita': (r) => r.status === 202 });
  let respondeu = false;
  while (!respondeu && Date.now() - inicio < 120000) {
    sleep(0.25);
    respondeu = (http.get(rota, opcoes).json() || []).length >= 2;
  }
  check(respondeu, { respondeu: Boolean });
  resposta.add(Date.now() - inicio);
}
