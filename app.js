(function(){
  var KEY = 'leh_lang';
  function stored(){ try { return localStorage.getItem(KEY); } catch (e) { return null; } }
  function save(l){ try { localStorage.setItem(KEY, l); } catch (e) {} }
  function initial(){
    var s = stored();
    if (s === 'hi' || s === 'en') return s;
    return (navigator.language || '').toLowerCase().indexOf('hi') === 0 ? 'hi' : 'en';
  }
  function ago(iso, l){
    var t = Date.parse(iso); if (isNaN(t)) return null;
    var m = Math.floor((Date.now() - t) / 60000);
    if (m < 0 || m > 60 * 24 * 3) return null;
    if (m < 2) return l === 'hi' ? 'अभी' : 'just now';
    if (m < 60) return l === 'hi' ? m + ' मिनट पहले' : m + ' min ago';
    var h = Math.floor(m / 60);
    if (h < 24) return l === 'hi' ? h + ' घंटे पहले' : h + ' hr ago';
    var d = Math.floor(h / 24);
    return l === 'hi' ? d + ' दिन पहले' : d + ' day' + (d > 1 ? 's' : '') + ' ago';
  }
  var cur = 'en';
  function refresh(){
    document.querySelectorAll('ul.news-list, ul.tk').forEach(function(ul){
      var f = ul.getAttribute('data-cf') || 'all';
      var items = ul.querySelectorAll('li[data-l]'), has = false;
      items.forEach(function(li){ if ((f === 'all' || li.getAttribute('data-c') === f) && li.getAttribute('data-l') === cur) has = true; });
      items.forEach(function(li){
        var inF = f === 'all' || li.getAttribute('data-c') === f;
        li.hidden = !inF || (has && li.getAttribute('data-l') !== cur);
      });
    });
    document.querySelectorAll('time[datetime]').forEach(function(el){
      if (!el.getAttribute('data-orig')) el.setAttribute('data-orig', el.textContent);
      var a = ago(el.getAttribute('datetime'), cur);
      el.textContent = a || el.getAttribute('data-orig') || '';
    });
  }
  function apply(l){
    cur = l;
    document.documentElement.setAttribute('data-lang', l);
    document.documentElement.lang = l === 'hi' ? 'hi' : 'en';
    document.querySelectorAll('.langbtn').forEach(function(b){ b.setAttribute('aria-pressed', b.getAttribute('data-l') === l ? 'true' : 'false'); });
    refresh();
  }
  document.querySelectorAll('.langbtn').forEach(function(b){
    b.addEventListener('click', function(){ var l = b.getAttribute('data-l'); save(l); apply(l); });
  });
  function setChip(f){
    var ul = document.querySelector('ul[data-cf]'); if (!ul) return;
    ul.setAttribute('data-cf', f);
    document.querySelectorAll('.chip-f').forEach(function(b){ b.classList.toggle('on', b.getAttribute('data-f') === f); });
    refresh();
  }
  document.querySelectorAll('.chip-f').forEach(function(b){
    b.addEventListener('click', function(){ var f = b.getAttribute('data-f'); setChip(f); try { history.replaceState(null, '', f === 'all' ? location.pathname : '#' + f); } catch (e) {} });
  });
  var y = document.getElementById('year'); if (y) y.textContent = new Date().getFullYear();
  window.LEH = { refresh: refresh };
  apply(initial());
  var h = (location.hash || '').slice(1); if (h && document.querySelector('.chip-f[data-f="' + h + '"]')) setChip(h);
})();
