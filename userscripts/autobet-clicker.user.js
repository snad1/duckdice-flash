// ==UserScript==
// @name        Autobet Clicker duckdice.io (Draggable + Working Observer)
// @namespace   Violentmonkey Scripts
// @match       https://duckdice.io/*
// @grant       GM_xmlhttpRequest
// @connect     127.0.0.1
// @version     3.7
// @author      -
// @description Draggable panel with working observer logic
// @icon         https://www.google.com/s2/favicons?sz=64&domain=duckdice.io
// ==/UserScript==

(function () {
  'use strict';

  console.log('Manual Autobet initialized - Press CTRL+SHIFT+S to start/stop');

  const selector = 'button#game-submit-button.game-controls__main-button';
  let isRunning = false;
  let observer = null;
  let isDragging = false;
  let dragStartX = 0;
  let dragStartY = 0;

  function createControlPanel() {
    const panel = document.createElement('div');
    panel.id = 'autobet-panel';
    panel.style.cssText = 'position: fixed; top: 10px; right: 10px; padding: 12px; background: #2c2c2c; color: white; border-radius: 8px; font-weight: bold; z-index: 9999; cursor: move; box-shadow: 0 4px 12px rgba(0,0,0,0.4); font-family: Arial, sans-serif; min-width: 200px; user-select: none;';

    panel.innerHTML = '<div style="margin-bottom: 8px; display: flex; align-items: center; gap: 8px;"><div id="status-indicator" style="width: 12px; height: 12px; border-radius: 50%; background: #f44336;"></div><span id="status-text">STOPPED</span></div><button id="toggle-btn" style="width: 100%; padding: 8px; background: #4CAF50; color: white; border: none; border-radius: 4px; cursor: pointer; font-weight: bold;">START</button><div style="margin-top: 8px; font-size: 10px; opacity: 0.6; text-align: center;">Drag panel to move</div>';

    document.body.appendChild(panel);
    makeDraggable(panel);

    document.getElementById('toggle-btn').addEventListener('click', function(e) {
      e.stopPropagation();
      toggleAutobet();
    });

    return panel;
  }

  function makeDraggable(element) {
    let pos1 = 0, pos2 = 0, pos3 = 0, pos4 = 0;

    element.onmousedown = dragMouseDown;

    function dragMouseDown(e) {
      if (e.target.id === 'toggle-btn') return;

      e.preventDefault();
      isDragging = false;
      dragStartX = e.clientX;
      dragStartY = e.clientY;
      pos3 = e.clientX;
      pos4 = e.clientY;
      document.onmouseup = closeDragElement;
      document.onmousemove = elementDrag;
    }

    function elementDrag(e) {
      e.preventDefault();

      const deltaX = Math.abs(e.clientX - dragStartX);
      const deltaY = Math.abs(e.clientY - dragStartY);
      if (deltaX > 5 || deltaY > 5) {
        isDragging = true;
      }

      pos1 = pos3 - e.clientX;
      pos2 = pos4 - e.clientY;
      pos3 = e.clientX;
      pos4 = e.clientY;
      element.style.top = (element.offsetTop - pos2) + 'px';
      element.style.left = (element.offsetLeft - pos1) + 'px';
      element.style.right = 'auto';
    }

    function closeDragElement() {
      document.onmouseup = null;
      document.onmousemove = null;
      setTimeout(function() {
        isDragging = false;
      }, 100);
    }
  }

  function updateStatus(running) {
    const indicator = document.getElementById('status-indicator');
    const text = document.getElementById('status-text');
    const btn = document.getElementById('toggle-btn');
    if (!indicator || !text || !btn) return;

    if (running) {
      indicator.style.background = '#4CAF50';
      text.textContent = 'RUNNING';
      btn.textContent = 'STOP';
      btn.style.background = '#f44336';
    } else {
      indicator.style.background = '#f44336';
      text.textContent = 'STOPPED';
      btn.textContent = 'START';
      btn.style.background = '#4CAF50';
    }
  }

  function isButtonReady() {
    const btn = document.querySelector(selector);
    if (!btn) return false;

    const btnText = btn.textContent.trim().toUpperCase();
    return btnText === 'FLASH' || btnText === 'START';
  }

  function getCurrentMode() {
    const btn = document.querySelector(selector);
    if (!btn) return 'UNKNOWN';

    const btnText = btn.textContent.trim().toUpperCase();
    if (btnText === 'FLASH' || btnText === 'FLASHING') return 'FLASH';
    if (btnText === 'START' || btnText === 'STOP' || btnText === 'STOPPING') return 'AUTO';
    return 'UNKNOWN';
  }

  function clickButton() {
    if (!isRunning) return;

    const btn = document.querySelector(selector);
    if (!btn) {
      console.log('Button not found');
      return;
    }

    if (isButtonReady()) {
      const mode = getCurrentMode();
      btn.click();
      console.log('Clicked ' + btn.textContent.trim() + ' (' + mode + ' mode) at ' + new Date().toLocaleTimeString());
    }
  }

  function startWatching() {
    if (observer) return;

    const targetNode = document.querySelector(selector);
    if (!targetNode) {
      console.log('Button not found, retrying in 1s...');
      setTimeout(startWatching, 1000);
      return;
    }

    observer = new MutationObserver(function() {
      if (!isRunning) return;

      if (isButtonReady()) {
        setTimeout(clickButton, 150);
      }
    });

    observer.observe(targetNode, {
      childList: true,
      subtree: true,
      characterData: true,
      attributes: true
    });

    const parent = targetNode.parentElement;
    if (parent) {
      observer.observe(parent, {
        childList: true,
        subtree: true
      });
    }

    const mode = getCurrentMode();
    console.log('Started watching button (' + mode + ' mode detected)');

    setTimeout(function() {
      if (isRunning && isButtonReady()) {
        clickButton();
      }
    }, 300);
  }

  function stopWatching() {
    if (observer) {
      observer.disconnect();
      observer = null;
      console.log('Stopped watching button');
    }
  }

  function setRunning(running) {
    if (running === isRunning) return;

    isRunning = running;
    updateStatus(isRunning);

    if (isRunning) {
      const mode = getCurrentMode();
      console.log('Auto-click STARTED (' + mode + ' mode) - Will auto-click when ready');
      startWatching();
    } else {
      console.log('Auto-click STOPPED');
      stopWatching();
    }
  }

  function toggleAutobet() {
    if (isDragging) return;
    setRunning(!isRunning);
  }

  // Telegram /run and /stop reach the page through the watcher on 127.0.0.1 inside the server container.
  // On a laptop nothing listens there, so the requests fail quietly and the panel works as before.
  const CONTROL_URL = 'http://127.0.0.1:8765/clicker';
  const APPLIED_KEY = 'flashClickerApplied';
  const PAGE_ID = Math.random().toString(36).slice(2, 10);

  function controlRequest(method, body, onLoad) {
    GM_xmlhttpRequest({
      method: method,
      url: CONTROL_URL,
      timeout: 1500,
      headers: { 'X-Flash-Clicker': '1', 'Content-Type': 'application/json' },
      data: body ? JSON.stringify(body) : undefined,
      onload: onLoad || function () {},
      onerror: function () {},
      ontimeout: function () {}
    });
  }

  function syncWithWatcher() {
    controlRequest('GET', null, function (res) {
      if (res.status === 200) {
        try {
          const cmd = JSON.parse(res.responseText);
          if (cmd.id && cmd.id !== localStorage.getItem(APPLIED_KEY) && cmd.age < 60) {
            setRunning(cmd.want === 'run');
            localStorage.setItem(APPLIED_KEY, cmd.id);
          }
        } catch (e) {
          console.log('Bad command from watcher');
        }
      }
      const btn = document.querySelector(selector);
      controlRequest('POST', {
        running: isRunning,
        button: btn ? btn.textContent.trim().toUpperCase().slice(0, 40) : '',
        applied: localStorage.getItem(APPLIED_KEY) || '',
        page: PAGE_ID
      });
    });
  }

  setInterval(syncWithWatcher, 2000);

  document.addEventListener('keydown', function(e) {
    if (e.ctrlKey && e.shiftKey && e.key.toLowerCase() === 's') {
      e.preventDefault();
      toggleAutobet();
    }
  });

  let lastUrl = location.href;
  new MutationObserver(function() {
    if (location.href !== lastUrl) {
      lastUrl = location.href;
      console.log('Route changed');
      if (isRunning) {
        stopWatching();
        setTimeout(startWatching, 1000);
      }
    }
  }).observe(document, { childList: true, subtree: true });

  function init() {
    if (document.body) {
      createControlPanel();
      console.log('Ready! Press CTRL+SHIFT+S or click START button');
      console.log('Works with both FLASH and AUTO modes');
    } else {
      setTimeout(init, 100);
    }
  }

  init();
})();
