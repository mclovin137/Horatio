# Toda mudança passa por uma comparação pareada

As duas versões respondem às mesmas perguntas, e o que decide são as discordâncias: McNemar exato por medida e bootstrap pareado para o tamanho da diferença. `horatio-evals comparar` sai com erro quando há piora significativa, ou quando um grupo crítico (rastreio e ataques) perde 2 casos ou mais, porque num grupo pequeno o teste estatístico não enxerga nada.

Na CI, a busca é comparada em todo PR que a altera: os modelos dela rodam na CPU do GitHub. A comparação do agente precisa de um modelo de 7B e fica num workflow manual.

Comparar só as médias foi rejeitado: uma média melhor pode esconder a perda de casos que não podem falhar. Ajustes olham só a partição `dev`; `teste` fica para o número final.
