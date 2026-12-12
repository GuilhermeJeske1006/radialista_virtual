# Locufy Executor da rádio

Aplicativo Electron dedicado ao computador que entrega áudio ao software de transmissão. Fechar a janela oculta o painel e mantém o processo de áudio. O menu e o ícone da bandeja permitem reabrir o painel e encerrar o executor explicitamente.

## Instalação e início

Requer Node.js com npm e uma sessão gráfica no computador da rádio. No diretório `executor-radio`, execute:

```sh
npm ci
npm start
```

O endereço padrão é `https://app.locufybr.com/live`. Para homologação local:

```sh
npm start -- --url=http://localhost:3000/live
```

Entre com a conta da rádio, escolha o programa e inicie a transmissão. As alterações do painel e da API deste projeto precisam estar publicadas no endereço escolhido para disponibilizar renovação de sessão, diagnósticos e proteção contra dois players. O executor não publica essas alterações automaticamente.

O perfil local guarda cookies e uma identidade estável do player. A identidade permanece após reiniciar o aplicativo; não copie o perfil para outro computador. A API reserva o programa antes de gerar conteúdo, impedindo que outra aba inicie geração simultânea. Uma reserva abandonada expira em até 120 segundos; com bloco associado, em 60 segundos.

## Saída para o software de transmissão

1. No mixer de áudio do sistema, selecione para Locufy Executor o dispositivo de saída usado pela rádio.
2. No software de transmissão, capture esse dispositivo ou a entrada correspondente do cabo virtual já utilizado pela rádio.
3. Reproduza uma faixa de teste, confira o medidor de entrada e escute o retorno. Ajuste nível e confirme ausência de retorno duplicado.
4. Feche a janela do executor e confirme que o medidor e o retorno continuam ativos. Reabra pelo ícone da bandeja.

O aplicativo usa a saída de áudio do sistema. Não configura drivers, cabo virtual, encoder ou software de transmissão. A seleção exata depende do sistema operacional e do equipamento da rádio. A integração física precisa ser validada nesse computador.

## Recuperação e operação

- Somente uma instância do aplicativo pode usar o perfil. O player da API também bloqueia concorrência por programa.
- Falha do processo de renderização ou do carregamento principal dispara recarga automática, com espera de 2 a 60 segundos. A identidade permanece durante a recuperação.
- O executor impede repouso automático enquanto está aberto. Suspensão forçada, desligamento e encerramento do aplicativo interrompem o áudio.
- Sessão válida é renovada durante o ao vivo. Se a credencial desaparecer ou for recusada, o painel solicita login sem desmontar a reprodução já preparada. Novas falas aguardam autenticação.
- Não há garantia de áudio contínuo durante falta de energia, perda prolongada de rede, crash do processo principal ou indisponibilidade da fonte musical. Conteúdo já preparado é limitado.
- A inicialização automática com o sistema e a instalação de um pacote assinado ainda não estão configuradas. Esta entrega executa pelo código-fonte.

Não execute o executor e o player normal do painel simultaneamente. Para observação, use telas que não iniciem reprodução. Teste de duas horas, reconexão do painel e encerramento no horário continuam necessários na homologação da rádio.

## Verificação automatizada

```sh
npm test
npm run test:smoke
```

O smoke test abre o Electron real com uma página local, verifica isolamento, identidade, bloqueio de repouso e avanço do relógio de áudio com a janela oculta. Depois força crash do renderizador e uma falha real de conexão durante carregamento, verificando recuperação automática e identidade estável. Usa sinal com ganho zero: não testa a placa de som nem o encoder da rádio. Foi executado em macOS; Windows e Linux precisam de homologação no ambiente de destino.

A página remota roda sem Node.js, com isolamento de contexto e sandbox. Novas janelas, webviews, permissões e navegação para outra origem são bloqueadas. Referências: [segurança do Electron](https://www.electronjs.org/docs/latest/tutorial/security) e [bloqueio de repouso](https://www.electronjs.org/docs/latest/api/power-save-blocker).
