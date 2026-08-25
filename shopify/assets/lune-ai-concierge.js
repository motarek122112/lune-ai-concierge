(() => {
  function boot() {
    const root = document.getElementById('LuneAIConcierge');
    if (!root || root.dataset.initialized === 'true') return;
    root.dataset.initialized = 'true';

    const apiUrl = root.dataset.apiUrl;
    const launcher = root.querySelector('.lune-ai__launcher');
    const panel = root.querySelector('.lune-ai__panel');
    const close = root.querySelector('.lune-ai__close');
    const form = root.querySelector('.lune-ai__form');
    const input = root.querySelector('.lune-ai__input');
    const send = root.querySelector('.lune-ai__send');
    const messages = root.querySelector('.lune-ai__messages');
    const status = root.querySelector('.lune-ai__status');
    const suggestions = root.querySelectorAll('[data-prompt]');

    const history = [];

    const setOpen = (open) => {
      root.classList.toggle('is-open', open);
      launcher.setAttribute('aria-expanded', String(open));
      panel.setAttribute('aria-hidden', String(!open));
      if (open) setTimeout(() => input.focus(), 80);
    };

    launcher.addEventListener('click', () => setOpen(!root.classList.contains('is-open')));
    close.addEventListener('click', () => setOpen(false));

    function addMessage(role, text, products = []) {
      const row = document.createElement('div');
      row.className = `lune-ai__message lune-ai__message--${role}`;

      const wrap = document.createElement('div');
      wrap.style.maxWidth = role === 'assistant' ? '92%' : '88%';

      const bubble = document.createElement('div');
      bubble.className = 'lune-ai__bubble';
      bubble.textContent = text;
      wrap.appendChild(bubble);

      if (role === 'assistant' && products.length) {
        const grid = document.createElement('div');
        grid.className = 'lune-ai__products';

        products.forEach((p) => {
          if (!p.url) return;
          const a = document.createElement('a');
          a.className = 'lune-ai__product';
          a.href = p.url;

          if (p.image) {
            const img = document.createElement('img');
            img.src = p.image;
            img.alt = p.title || 'LUNE product';
            img.loading = 'lazy';
            a.appendChild(img);
          } else {
            const ph = document.createElement('div');
            ph.style.width = '62px';
            ph.style.height = '76px';
            a.appendChild(ph);
          }

          const info = document.createElement('div');
          const title = document.createElement('div');
          title.className = 'lune-ai__product-title';
          title.textContent = p.title || '';
          info.appendChild(title);

          if (p.price) {
            const price = document.createElement('div');
            price.className = 'lune-ai__product-price';
            price.textContent = p.price;
            info.appendChild(price);
          }

          const arrow = document.createElement('span');
          arrow.className = 'lune-ai__product-arrow';
          arrow.textContent = '↗';

          a.appendChild(info);
          a.appendChild(arrow);
          grid.appendChild(a);
        });

        wrap.appendChild(grid);
      }

      row.appendChild(wrap);
      messages.appendChild(row);
      messages.scrollTop = messages.scrollHeight;
    }

    async function sendMessage(text) {
      text = String(text || '').trim();
      if (!text) return;

      addMessage('user', text);
      history.push({ role: 'user', content: text });
      input.value = '';
      send.disabled = true;
      status.textContent = 'LUNE is considering your request…';

      try {
        const response = await fetch(apiUrl, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            message: text,
            history: history.slice(-8),
            page_url: window.location.href,
            page_title: document.title
          })
        });

        const payload = await response.json();
        if (!response.ok) {
          throw new Error(payload.detail || 'The concierge is temporarily unavailable.');
        }

        const answer = payload.answer || 'I could not find an answer in the store information.';
        addMessage('assistant', answer, payload.products || []);
        history.push({ role: 'assistant', content: answer });
      } catch (error) {
        addMessage('assistant', 'I’m temporarily unavailable. Please try again in a moment.');
        console.error('LUNE Concierge:', error);
      } finally {
        send.disabled = false;
        status.textContent = '';
        input.focus();
      }
    }

    form.addEventListener('submit', (event) => {
      event.preventDefault();
      sendMessage(input.value);
    });

    input.addEventListener('keydown', (event) => {
      if (event.key === 'Enter' && !event.shiftKey) {
        event.preventDefault();
        form.requestSubmit();
      }
    });

    suggestions.forEach((button) => {
      button.addEventListener('click', () => sendMessage(button.dataset.prompt));
    });
  }

  document.addEventListener('DOMContentLoaded', boot);
  document.addEventListener('shopify:section:load', boot);
  if (document.readyState !== 'loading') boot();
})();
