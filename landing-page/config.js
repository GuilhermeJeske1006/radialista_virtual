// Contato comercial e destino do painel da landing.
window.LOCUFY_CONFIG = { appUrl: 'https://app.locufybr.com', whatsappNumber: '5547991268815', eventsUrl: 'https://app.locufybr.com/api/funnel/events' };

// GERADO por backend/scripts/gerar_precos_landing.py: não edite os números à mão.
// Plano único (Locufy Flex): o cliente não escolhe modelo. O preço por hora depende do tipo de programa, porque
// programa com mais conversa tem mais fala. Base: simulação de 1 h com LLM real (claude-sonnet-5-5 + voz
// eleven_v4), tarifas de referência, câmbio R$ 5.50, fator 2× e sem cache
// de prompt (pior caso). Ver docs/analises/2026-12-01-custo-por-tipo-de-programa.md.
// porMensagem: resposta de WhatsApp (1.500/150 tokens + 3 classificações), estimativa ainda não medida em produção.
window.LOCUFY_PRECOS = {
  mensalidade: 69.9,
  plano: { nome: 'Locufy', texto: 'Claude Sonnet 5.5', voz: 'ElevenLabs v4' },
  porMensagem: 0.07,
  perfis: [
    { id: 'musical_enxuto', nome: 'Musical enxuto', descricao: 'Pouca fala: o locutor só situa a música.', minutos: 1.7, porHora: 3.66 },
    { id: 'popular', nome: 'Popular e regional', descricao: 'Recados, histórias curtas e vida local entre as músicas.', minutos: 4.7, porHora: 6.71 },
    { id: 'musical_curado', nome: 'Musical com locutor', descricao: 'Música no centro, com links de rádio entre as faixas.', minutos: 6.5, porHora: 11.08 },
    { id: 'variedades', nome: 'Variedades e conversa', descricao: 'Muita fala: serviço, assuntos do dia e quadros.', minutos: 18.8, porHora: 22.45 },
  ],
};
