const appUrl = new URL(window.LOCUFY_CONFIG?.appUrl || 'https://app.locufybr.com');
if (!['http:', 'https:'].includes(appUrl.protocol)) throw new Error('Configure appUrl com uma URL HTTP ou HTTPS.');
const campaign = new URLSearchParams(location.search);
const allowedParams = ['utm_source', 'utm_medium', 'utm_campaign', 'utm_content', 'utm_term'];
document.querySelectorAll('[data-route]').forEach(link => {
  const target = new URL(link.dataset.route, `${appUrl.href.replace(/\/$/, '')}/`);
  if (['flex'].includes(link.dataset.plan)) target.searchParams.set('plano', link.dataset.plan);
  if (link.dataset.route === 'register') {
    allowedParams.forEach(key => { if (campaign.has(key)) target.searchParams.set(key, campaign.get(key)); });
    link.addEventListener('click', () => {
      // Evento local para integração futura; não envia dados para terceiros.
      window.dispatchEvent(new CustomEvent('locufy:conversion', { detail: { location: link.dataset.location, destination: target.href } }));
    });
  }
  link.href = target.href;
});
document.getElementById('year').textContent = String(new Date().getFullYear());

const dialog = document.querySelector('.image-dialog');
let imageTrigger;
document.querySelectorAll('[data-lightbox]').forEach(link => {
  link.addEventListener('click', event => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button !== 0 || !dialog.showModal) return;
    event.preventDefault();
    imageTrigger = link;
    const preview = document.getElementById('image-dialog-image');
    preview.src = link.href;
    preview.alt = link.querySelector('img').alt;
    document.getElementById('image-dialog-caption').textContent = link.dataset.caption;
    dialog.showModal();
    document.body.classList.add('dialog-open');
  });
});
dialog.querySelector('button').addEventListener('click', () => dialog.close());
dialog.addEventListener('click', event => { if (event.target === dialog) { const rect=dialog.getBoundingClientRect(); if(event.clientX<rect.left || event.clientX>rect.right || event.clientY<rect.top || event.clientY>rect.bottom) dialog.close(); } });
dialog.addEventListener('close', () => { document.body.classList.remove('dialog-open'); imageTrigger?.focus({ preventScroll: true }); });

const whatsappNumber = window.LOCUFY_CONFIG?.whatsappNumber;
if (/^\d{10,15}$/.test(whatsappNumber || '')) {
  document.querySelectorAll('[data-whatsapp]').forEach(link => {
    const message = link.dataset.plan
      ? 'Olá! Quero estimar o preço do Locufy para minha rádio.'
      : 'Olá! Quero conhecer o Locufy para minha rádio.';
    const url = new URL(`https://wa.me/${whatsappNumber}`);
    url.searchParams.set('text', message);
    link.href = url.href;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
  });
}

// Enhancement only: sem JavaScript a tabela estática de preço por hora continua visível.
const precos = window.LOCUFY_PRECOS;
const calc = document.querySelector('[data-calc]');
if (calc && precos?.perfis?.length) {
  const reais = valor => valor.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' });
  const select = calc.elements.perfil;
  precos.perfis.forEach(p => select.add(new Option(`${p.nome} · ≈ ${reais(p.porHora)}/h`, p.id)));
  select.value = (precos.perfis.find(p => p.id === 'musical_curado') || precos.perfis[0]).id;
  const total = calc.querySelector('[data-total]');
  const detalhe = calc.querySelector('[data-detalhe]');
  const numero = (campo, min, max) => Math.min(max, Math.max(min, Number(campo.value) || 0));

  function atualizar() {
    const perfil = precos.perfis.find(item => item.id === select.value);
    const horasMes = numero(calc.elements.horas, 1, 24) * numero(calc.elements.dias, 1, 7) * 30 / 7;
    const locucao = perfil.porHora * horasMes;
    const whatsapp = precos.porMensagem * numero(calc.elements.mensagens, 0, 100000);
    total.textContent = `≈ ${reais(precos.mensalidade + locucao + whatsapp)}`;
    detalhe.textContent = `Mensalidade ${reais(precos.mensalidade)} + locução ≈ ${reais(locucao)} (${Math.round(horasMes)} h no mês) + WhatsApp ≈ ${reais(whatsapp)}`;
  }
  calc.addEventListener('input', atualizar);
  calc.addEventListener('submit', event => event.preventDefault());
  calc.hidden = false;
  atualizar();
}

// Sobre o hero, o botão flutuante do WhatsApp fica só com o ícone para não cobrir o card de áudio.
const botaoWhatsapp = document.querySelector('.wa');
const hero = document.querySelector('.hero-shell');
if (botaoWhatsapp && hero && 'IntersectionObserver' in window) {
  new IntersectionObserver(([entrada]) => botaoWhatsapp.classList.toggle('is-compact', entrada.isIntersecting), { threshold: 0.25 }).observe(hero);
}
