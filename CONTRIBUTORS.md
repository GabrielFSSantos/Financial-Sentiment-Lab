# Contribuidores

Este documento reconhece as pessoas que colaboram com o desenvolvimento científico e técnico do Financial Sentiment Lab, além dos autores identificados em [AUTHORS.md](AUTHORS.md).

As contribuições são registradas de acordo com as atividades efetivamente realizadas, incluindo a preparação e avaliação dos dados, a discussão dos procedimentos metodológicos e o apoio à infraestrutura da pesquisa.

A participação como colaborador não implica automaticamente autoria do software ou coautoria de publicações científicas. A atribuição de autoria e o reconhecimento das contribuições acadêmicas serão definidos conforme a natureza das atividades realizadas e os critérios aplicáveis a cada publicação.

Decisão metodológica de referência humana e crédito nominal: **DR-016** ([`docs/research_trail/decision-register.md`](docs/research_trail/decision-register.md)).

## Colaboração na avaliação humana

A avaliação humana constitui uma etapa importante da pesquisa, destinada a examinar se os classificadores automáticos identificam adequadamente a orientação econômico-financeira das notícias relacionadas à Sabesp.

A campanha principal foi organizada com uma amostra comum de 120 notícias, destinada à avaliação individual e independente por três colaboradores. A participação de múltiplos avaliadores permite investigar a concordância dos julgamentos e construir uma referência humana para a comparação dos métodos de classificação.

Os créditos abaixo distinguem as contribuições já realizadas daquelas previstas para a continuidade da campanha.

| Colaborador | Perfil acadêmico | Contribuição | Crédito na dissertação |
| ----------- | ---------------- | ------------ | ---------------------- |
| [Raphael Coutinho Veloso](https://www.linkedin.com/in/rcveloso/) | Mestrando em Pesquisa Operacional, com vínculo ao ITA. | Colaboração na discussão da tarefa de classificação econômico-financeira e na anotação exploratória das notícias. Integra a campanha principal de avaliação humana. | Agradecimentos; metodologia e apêndice quando os julgamentos forem incorporados. |
| [Marcela Aparecida Rodrigues](https://busca-cv-lattes.cnpq.br/curriculo/2937355394220893) | Economista pela UFSJ e mestranda em Desenvolvimento, Planejamento e Território pela UFSJ. | Colaboração na preparação da avaliação humana e participação prevista na classificação independente das notícias sobre a Sabesp. | Agradecimentos; metodologia e apêndice quando os julgamentos forem incorporados. |
| [João P. Nascimento](https://www.linkedin.com/in/jo%C3%A3o-pedro-nascimento-de-sousa-617104393) | Avaliador humano colaborador da pesquisa. | Participação prevista na avaliação independente das notícias sobre a Sabesp, conforme o protocolo da campanha principal. | Agradecimentos; metodologia e apêndice quando os julgamentos forem incorporados. |

As contribuições individuais serão atualizadas conforme a realização das atividades e a consolidação da referência humana. Os julgamentos produzidos pelos participantes serão preservados independentemente do procedimento posterior de consenso, respeitando os critérios metodológicos e as condições de divulgação dos dados.

## Infraestrutura computacional (HPC)

| Nome | Papel | Contribuição | Crédito na dissertação |
| ---- | ----- | ------------ | ---------------------- |
| [Iago Araújo de Oliveira](https://busca-cv-lattes.cnpq.br/curriculo/6905100939725024) | Consultoria técnica — Santos Dumont (LNCC) | Orientação na preparação para execução no cluster: jobs Slurm não interativos, separação entre pipeline da aplicação e arquivos de submissão (`.srm`), preflight, logs e uso de recursos; discussão de paralelização e dependências (PyTorch/Transformers). Mestrando. | Agradecimentos; seção de registro e ambiente de execução (metodologia). |