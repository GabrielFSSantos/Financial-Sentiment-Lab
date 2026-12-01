# Anotação manual e avaliação do classificador (PT)

Controla a **qualidade do sinal** (FinBERT-PT-BR e variantes), não o treino de um novo classificador.

## Dados canônicos

| Artefato | Caminho |
| --- | --- |
| Rótulos (wide) | `data/water_utilities_corpus/manual_labels_100.csv` |
| Rótulos (long, multianotador) | `data/water_utilities_corpus/annotations_long.csv` |
| Corpus | `data/water_utilities_corpus/articles_strict_sabesp.csv` |

**Pergunta de anotação:** com **título + texto**, o fato é favorável, desfavorável ou neutro **para a empresa-alvo** (Sabesp)? Classes: `POSITIVE`, `NEGATIVE`, `NEUTRAL`.

**Entrada dos modelos:** `text_compose` (`titulo` + `\n\n` + `noticia`) em `configs/campaigns/datasets.yaml`.

## Governança (DR-016)

A campanha oficial de avaliação humana da Sabesp utiliza uma amostra comum de 120 notícias, destinada à classificação individual e independente por três colaboradores convidados.

Os participantes possuem trajetórias acadêmicas distintas, incluindo formação e vínculos de pós-graduação pertinentes à pesquisa. Suas contribuições são reconhecidas nominalmente conforme as informações fornecidas e as condições de divulgação autorizadas.

Cada participante recebe os mesmos documentos e instruções, sem acesso aos julgamentos dos demais ou às previsões dos classificadores automáticos.

O desenho prevê 360 julgamentos individuais. A referência humana consolidada será produzida após a realização das avaliações, o cálculo das medidas de concordância e o tratamento documentado das divergências.

As classificações exploratórias são preservadas separadamente e não são promovidas automaticamente à referência independente da campanha oficial.

| Regra | Descrição |
| --- | --- |
| Participantes | Três avaliadores humanos independentes convidados para a campanha principal |
| Amostra | As mesmas 120 notícias destinadas aos três participantes |
| Julgamentos | Até 360 avaliações individuais planejadas |
| Independência | Sem acesso aos julgamentos de terceiros ou previsões dos modelos |
| Consenso | Maioria simples; empate 1-1-1 com três classes → adjudicação documentada |
| Concordância | Avaliada antes da adjudicação (Cohen por pares, Fleiss e α de Krippendorff quando aplicável) |
| Referência humana | Consolidada somente após os julgamentos efetivamente realizados |
| Material exploratório | Preservado como histórico e desenvolvimento, conforme proveniência |
| Crédito acadêmico | Reconhecimento nominal em [CONTRIBUTORS.md](../../CONTRIBUTORS.md) |
| Rodadas do mestrando | Diagnóstico histórico — **não** gold definitivo |
| LLM juiz | Piloto opcional (DR-007); **não** integra consenso humano |

Os registros administrativos dos participantes permanecem fora da documentação operacional pública deste repositório.

### Exposição e holdout (DR-024)

O mapa `exposure_registry` (IDs com `blocks_evaluation` e classes de exposição) é mantido no planejamento da pesquisa, não versionado no repositório público. O JSON deve incluir `policy_version` (ex.: `2026-11-28`) e o objeto `by_id`. Para pipelines confirmatórios no clone local, use uma cópia em path controlado (por exemplo `FSL_EXPOSURE_REGISTRY`) e chame `load_blocks_evaluation(registry, required=True)` em `modules/datasets/exposure_policy.py`. Ausência, JSON vazio ou estrutura inválida com `required=True` interrompe a execução (fail-closed).

Importar exportações de planilha para os CSV canônicos preservando colunas por anotador e `annotations_long.csv`.

**Formação ITI-v2:** só atualize `manual_labels_100.csv` e `annotations_long.csv` após **codebook congelado** e registro da versão de protocolo no nome do arquivo ou em `versao_protocolo`. Rótulos de rodadas exploratórias ou piloto pré-G1 permanecem fora do gate FinBERT (DR-006) e fora de métricas confirmatórias; use cópias com sufixo ou diretório de diagnóstico se precisar versionar no disco.

**Qualidade textual do pacote operacional (100):** heurísticas em `modules/datasets/corpus_quality.py` (DR-022) excluem corpo=título, roundup e paywall Valor offline; a coleta futura aplica o mesmo gate em `build_strict_corpus`. Renovar os 100 itens nas planilhas de rotulação **não** altera sozinho os CSV canônicos até import explícito pós-adjudicação.

**Tríade pré-coleta (DR-032):** *inelegível* = não entra na população de sorteio; *inconclusivo* = surpresa na leitura do texto congelado; *neutro* = evidência válida sem direção predominante para a Sabesp.

**Campanha oficial 120 (DR-028 → DEFINITIVE):** manifestos v1–v3 são histórico; o sorteio **DEFINITIVE** é único sobre a população já elegível (sem substituição pós-draw). Cada notícia da amostra final passa por auditoria (`annotation_eligibility` + qualidade textual). Os três avaliadores leem o **mesmo texto congelado** exportado do corpus (`text_sha256`), não o site ao vivo. *Inconclusivo* reserva-se a surpresas durante a leitura — não substitui pré-triagem de itens inadequados.

## Métricas

| Situação | Métrica | Referência |
|----------|---------|------------|
| 2 anotadores | Cohen κ, % acordo | Cohen (1960); Artstein e Poesio (2008) |
| ≥3 anotadores no mesmo item | κ de Fleiss | Fleiss (1971) — ver nota em `references/notas/fleiss1971.md` |
| Humano × FinBERT | Acurácia, κ (N explícito) | Gate operacional DR-006: ~70% ou κ≥0,40 no corpus de saneamento |

IAA humana ≠ concordância humano×modelo.

## Comandos

```bash
python -m modules.evaluation classifier-pt prepare
python -m modules.evaluation classifier-pt run
python -m modules.evaluation llm-judge-pilot --limit 10 --mock   # opcional
```

### ITI-v2 (pacote cego, P06)

```bash
./scripts/campaigns/iti_v2.sh export-annotation-blind
python -m modules.evaluation.manual_labels import-blind \
  --responses <planilha.csv> --manual data/water_utilities_corpus/manual_labels_100.csv \
  --output data/water_utilities_corpus/manual_labels_import.csv
```

Saída padrão: `outputs/campaigns/iti_v2/annotation_blind_pack/`.

Narrativa: [part-04 §4.4](../research_trail/part-04-results.md) · DRs: [decision-register.md](../research_trail/decision-register.md). **Créditos por nome:** [CONTRIBUTORS.md](../../CONTRIBUTORS.md) e manuscrito em `docs/dissertacao_ppgcc/` (agradecimentos e apêndice de anotação).

## Próxima avaliação (recorte contextual)

A campanha ITI-v2 usa `entity_context_v1` como view primária; a amostra de κ reportada na qualificação segue **título + corpo** (`text_compose`). Após merge da referência independente (P06), recalcular FinBERT × humano **no mesmo recorte contextual** que alimenta o ITI-H7, com N e protocolo documentados, antes de usar κ como gate de validade do sinal temporal.
