'use strict';
/* ======================================================================
   Autocomplétion de la console : commandes, options, joueurs en ligne.
   Chargé après app.js (utilise $, esc, api et S).
   ====================================================================== */

const PLAYER = { name: '<joueur>', kind: 'player' };
const TARGET = { name: '<cible>', kind: 'target' };
const choice = (name, values) => ({ name, values });
const free = (name) => ({ name });
const GAMEMODES = ['survival', 'creative', 'adventure', 'spectator'];

const GAMERULES = ['keepInventory', 'doDaylightCycle', 'doWeatherCycle', 'doMobSpawning', 'mobGriefing', 'doFireTick',
  'doInsomnia', 'doImmediateRespawn', 'naturalRegeneration', 'pvp', 'showDeathMessages', 'announceAdvancements',
  'playersSleepingPercentage', 'randomTickSpeed', 'spawnRadius', 'commandBlockOutput', 'sendCommandFeedback',
  'doTileDrops', 'doEntityDrops', 'fallDamage', 'fireDamage', 'drowningDamage', 'freezeDamage', 'disableRaids',
  'doPatrolSpawning', 'doTraderSpawning', 'maxEntityCramming', 'forgiveDeadPlayers', 'universalAnger'];
const EFFECTS = ['speed', 'slowness', 'haste', 'mining_fatigue', 'strength', 'instant_health', 'instant_damage',
  'jump_boost', 'nausea', 'regeneration', 'resistance', 'fire_resistance', 'water_breathing', 'invisibility',
  'blindness', 'night_vision', 'hunger', 'weakness', 'poison', 'wither', 'health_boost', 'absorption', 'saturation',
  'glowing', 'levitation', 'luck', 'slow_falling', 'conduit_power', 'dolphins_grace', 'darkness'];
const ITEMS = ['diamond', 'diamond_sword', 'diamond_pickaxe', 'netherite_ingot', 'iron_ingot', 'gold_ingot', 'emerald',
  'cooked_beef', 'golden_apple', 'enchanted_golden_apple', 'ender_pearl', 'elytra', 'firework_rocket', 'torch',
  'oak_log', 'stone', 'cobblestone', 'glass', 'tnt', 'bread', 'arrow', 'bow', 'shield', 'totem_of_undying', 'experience_bottle'];
const ENTITIES = ['zombie', 'skeleton', 'creeper', 'spider', 'enderman', 'cow', 'pig', 'sheep', 'chicken', 'horse',
  'wolf', 'cat', 'villager', 'iron_golem', 'lightning_bolt', 'ender_dragon', 'wither', 'warden', 'allay', 'axolotl'];
const ENCHANTS = ['sharpness', 'protection', 'efficiency', 'unbreaking', 'fortune', 'silk_touch', 'mending', 'looting',
  'power', 'infinity', 'feather_falling', 'respiration', 'aqua_affinity', 'thorns', 'fire_aspect', 'knockback', 'sweeping_edge'];

// Arguments de chaque commande. Un argument peut dépendre des précédents (fonction qui reçoit les mots déjà tapés).
const COMMANDS = {
  help: [free('[commande]')], list: [], seed: [], stop: [], reload: [],
  'save-all': [choice('[flush]', ['flush'])], 'save-on': [], 'save-off': [],
  say: [free('<message>')], me: [free('<action>')],
  tell: [PLAYER, free('<message>')], msg: [PLAYER, free('<message>')], w: [PLAYER, free('<message>')],
  op: [PLAYER], deop: [PLAYER], kick: [PLAYER, free('[raison]')], ban: [PLAYER, free('[raison]')],
  'ban-ip': [free('<ip|joueur>'), free('[raison]')], pardon: [free('<joueur banni>')], 'pardon-ip': [free('<ip>')],
  banlist: [choice('[ips|players]', ['ips', 'players'])],
  whitelist: [choice('<action>', ['on', 'off', 'add', 'remove', 'list', 'reload']),
    (w) => (['add', 'remove'].includes(w[1]) ? PLAYER : null)],
  gamemode: [choice('<mode>', GAMEMODES), { ...PLAYER, name: '[joueur]' }],
  defaultgamemode: [choice('<mode>', GAMEMODES)],
  difficulty: [choice('<difficulté>', ['peaceful', 'easy', 'normal', 'hard'])],
  time: [choice('<action>', ['set', 'add', 'query']),
    (w) => (w[1] === 'set' ? choice('<moment>', ['day', 'noon', 'night', 'midnight'])
      : w[1] === 'query' ? choice('<type>', ['daytime', 'gametime', 'day']) : free('<ticks>'))],
  weather: [choice('<météo>', ['clear', 'rain', 'thunder']), free('[durée]')],
  tp: [TARGET, { ...PLAYER, name: '<destination|x>' }, free('[y]'), free('[z]')],
  teleport: [TARGET, { ...PLAYER, name: '<destination|x>' }, free('[y]'), free('[z]')],
  give: [TARGET, choice('<objet>', ITEMS), free('[quantité]')],
  clear: [{ ...TARGET, name: '[cible]' }, choice('[objet]', ITEMS), free('[quantité]')],
  kill: [{ ...TARGET, name: '[cible]' }],
  effect: [choice('<action>', ['give', 'clear']), TARGET,
    (w) => (w[1] === 'give' ? choice('<effet>', EFFECTS) : choice('[effet]', EFFECTS)), free('[secondes]'), free('[niveau]')],
  enchant: [TARGET, choice('<enchantement>', ENCHANTS), free('[niveau]')],
  xp: [choice('<action>', ['add', 'set', 'query']), TARGET, free('<quantité>'), choice('[unité]', ['points', 'levels'])],
  experience: [choice('<action>', ['add', 'set', 'query']), TARGET, free('<quantité>'), choice('[unité]', ['points', 'levels'])],
  gamerule: [choice('<règle>', GAMERULES), choice('[valeur]', ['true', 'false'])],
  summon: [choice('<entité>', ENTITIES), free('[x]'), free('[y]'), free('[z]')],
  spawnpoint: [{ ...TARGET, name: '[cible]' }, free('[x]'), free('[y]'), free('[z]')],
  setworldspawn: [free('[x]'), free('[y]'), free('[z]')],
  worldborder: [choice('<action>', ['set', 'add', 'center', 'get', 'damage', 'warning']), free('<valeur>')],
  locate: [choice('<type>', ['structure', 'biome', 'poi']), free('<nom>')],
  tick: [choice('<action>', ['query', 'rate', 'freeze', 'unfreeze', 'step', 'sprint'])],
  'whitelist-reload': [],
};

// Commandes de Minecraft lui-même : sert à ne pas les présenter comme des commandes de mods.
const VANILLA = new Set(['advancement', 'attribute', 'ban', 'ban-ip', 'banlist', 'bossbar', 'clear', 'clone', 'damage',
  'data', 'datapack', 'debug', 'defaultgamemode', 'deop', 'difficulty', 'effect', 'enchant', 'execute', 'experience', 'fill',
  'fillbiome', 'forceload', 'function', 'gamemode', 'gamerule', 'give', 'help', 'item', 'jfr', 'kick', 'kill', 'list',
  'locate', 'loot', 'me', 'msg', 'op', 'pardon', 'pardon-ip', 'particle', 'perf', 'place', 'playsound', 'publish', 'random',
  'recipe', 'reload', 'return', 'ride', 'rotate', 'save-all', 'save-off', 'save-on', 'say', 'schedule', 'scoreboard', 'seed',
  'setblock', 'setidletimeout', 'setworldspawn', 'spawnpoint', 'spectate', 'spreadplayers', 'stop', 'stopsound', 'summon',
  'tag', 'team', 'teammsg', 'teleport', 'tell', 'tellraw', 'test', 'tick', 'time', 'title', 'tm', 'tp', 'transfer',
  'trigger', 'w', 'weather', 'whitelist', 'worldborder', 'xp']);

const consoleState = { extra: [], players: [], playersAt: 0, helpFor: null, index: -1, history: [], historyPos: -1,
  usages: {}, detailed: new Set() };

// Joueurs en ligne (via « list ») et commandes des plugins/mods (via « help »), récupérés sans gêner l'utilisateur.
async function consoleRefresh(force = false) {
  if (!S.sel) return;
  const run = (command) => api(`/servers/${encodeURIComponent(S.sel)}/command`, { method: 'POST', body: { command } })
    .then((r) => cleanLog(r.output)).catch(() => '');
  if (force || Date.now() - consoleState.playersAt > 20000) {
    consoleState.playersAt = Date.now();
    const out = await run('list');
    const names = out.includes(':') ? out.slice(out.lastIndexOf(':') + 1) : '';
    consoleState.players = names.split(',').map((n) => n.trim()).filter((n) => /^[A-Za-z0-9_]{1,16}$/.test(n));
  }
  if (consoleState.helpFor !== S.sel) {
    // « minecraft:help » liste toutes les commandes enregistrées (jeu, mods, et plugins sur Paper) avec leur syntaxe ;
    // « help » sert de repli (sur Paper, c'est l'aide paginée de Bukkit).
    let out = await run('minecraft:help');
    if (!parseUsages(out).length) out = await run('help');
    const lines = parseUsages(out);
    if (lines.length) {                    // serveur arrêté ou en démarrage : on réessaiera plus tard
      consoleState.helpFor = S.sel;
      consoleState.usages = {};
      consoleState.detailed = new Set();
      addUsages(lines);
      consoleState.extra = Object.keys(consoleState.usages).filter((n) => !(n in COMMANDS)).sort();
    }
  }
}

/* ---------- Syntaxe des commandes des mods (format « Brigadier » renvoyé par help) ---------- */

// « /forge (tps|track) <x> /mod list » -> ["forge (tps|track) <x>", "mod list"] (la sortie RCON peut coller les lignes).
function parseUsages(text) {
  const t = cleanLog(text || '').replace(/(^|[\s)\]>])\/(?=[a-z0-9_.-]+(?:[\s(<[]|$))/gi, '$1\n/');
  return t.split('\n').map((l) => l.trim()).filter((l) => /^\/[a-z0-9_.-]+/i.test(l)).map((l) => l.slice(1).replace(/\s+/g, ' '));
}

function addUsages(lines) {
  for (const line of lines) {
    const name = line.split(' ')[0].toLowerCase().replace(/:$/, '');
    if (!name || name.includes(':')) continue;                 // doublons « mod:commande »
    const list = (consoleState.usages[name] = consoleState.usages[name] || []);
    if (!list.includes(line)) list.push(line);
  }
}

// Découpe une syntaxe en éléments, sans couper l'intérieur des (…), <…> et […].
function usageTokens(line) {
  const tokens = [];
  let depth = 0, cur = '';
  for (const ch of line) {
    if ('([<'.includes(ch)) depth++;
    if (')]>'.includes(ch)) depth--;
    if (ch === ' ' && depth <= 0) { if (cur) tokens.push(cur); cur = ''; } else cur += ch;
  }
  if (cur) tokens.push(cur);
  return tokens.slice(1);                                      // sans le nom de la commande
}

// Ce qu'accepte un élément : mots fixes possibles, et s'il accepte aussi une valeur libre.
function tokenInfo(token) {
  const inner = token.replace(/^\[(.*)\]$/, '$1');
  if (/^\(.*\)$/.test(inner)) {
    const alts = inner.slice(1, -1).split('|').map((a) => a.trim().split(' ')[0]);
    return { literals: alts.filter((a) => !a.startsWith('<')), free: alts.some((a) => a.startsWith('<')), name: inner };
  }
  if (inner.startsWith('<')) return { literals: [], free: true, name: inner };
  return { literals: [inner], free: false, name: inner };
}

async function loadDetails(command) {
  if (consoleState.detailed.has(command) || !S.sel) return;
  consoleState.detailed.add(command);
  const out = await api(`/servers/${encodeURIComponent(S.sel)}/command`, { method: 'POST', body: { command: `minecraft:help ${command}` } })
    .then((r) => r.output).catch(() => '');
  addUsages(parseUsages(out).filter((l) => l.toLowerCase().startsWith(command)));
  consoleRender();
}

// Suggestions pour une commande de mod : on suit chaque syntaxe connue avec les mots déjà tapés.
function modSuggest(command, words) {
  if (!consoleState.detailed.has(command)) loadDetails(command);
  const typed = words.slice(1, -1).map((w) => w.toLowerCase());
  const current = words[words.length - 1].toLowerCase();
  const values = new Set(), lines = [];
  for (const line of consoleState.usages[command] || []) {
    const tokens = usageTokens(line);
    const fits = typed.every((w, i) => {
      if (!tokens[i]) return false;
      const t = tokenInfo(tokens[i]);
      return t.free || t.literals.some((l) => l.toLowerCase() === w);
    });
    if (!fits) continue;
    const next = tokens[typed.length];
    lines.push(tokens.map((t, i) => (i === typed.length ? `<b>${esc(t)}</b>` : esc(t))).join(' '));
    if (!next) continue;
    const info = tokenInfo(next);
    info.literals.forEach((l) => values.add(l));
    if (info.free && /target|player|joueur|entit/i.test(info.name)) {
      [...consoleState.players, '@a', '@p', '@r', '@s', '@e'].forEach((p) => values.add(p));
    }
  }
  const items = [...values].filter((v) => v.toLowerCase().startsWith(current) && v.toLowerCase() !== current)
    .slice(0, 40).map((v) => ({ value: v, hint: '' }));
  const shown = [...new Set(lines)].slice(0, 3);
  return { items, usage: shown.length ? shown.map((l) => `<span class="mono">${esc(command)}</span> ${l}`).join('<br>') : '' };
}

function argSpec(command, index, words) {
  const spec = (COMMANDS[command] || [])[index];
  return typeof spec === 'function' ? spec(words) : spec || null;
}

function argValues(spec) {
  if (!spec) return [];
  if (spec.kind === 'player') return consoleState.players;
  if (spec.kind === 'target') return [...consoleState.players, '@a', '@p', '@r', '@s', '@e'];
  return spec.values || [];
}

// Suggestions et ligne de syntaxe pour le texte saisi.
function consoleSuggest(text) {
  const words = text.replace(/^\//, '').split(' ');
  const current = words[words.length - 1];
  if (words.length === 1) {
    const q = current.toLowerCase();
    const names = [...Object.keys(COMMANDS), ...consoleState.extra].filter((n) => n.startsWith(q)).sort();
    const hint = (n) => (COMMANDS[n] ? usage(n) : esc(rootUsage(n)));
    return {
      items: q || names.length < 60 ? names.slice(0, 40).map((n) => ({ value: n, hint: hint(n) })) : [],
      usage: names.length === 1 || COMMANDS[q] ? usage(COMMANDS[q] ? q : names[0], -1) : '',
    };
  }
  const command = words[0].toLowerCase();
  if (!COMMANDS[command] && consoleState.usages?.[command]) return modSuggest(command, words);
  const index = words.length - 2;
  const spec = argSpec(command, index, words);
  const items = argValues(spec).filter((v) => v.toLowerCase().startsWith(current.toLowerCase()) && v !== current)
    .slice(0, 40).map((v) => ({ value: v, hint: '' }));
  return { items, usage: COMMANDS[command] ? usage(command, index, words) : '' };
}

// Syntaxe générale d'une commande de mod (première ligne renvoyée par help, sans le nom).
function rootUsage(command) {
  const line = (consoleState.usages?.[command] || [])[0] || '';
  return line.split(' ').slice(1).join(' ');
}

function usage(command, active = -2, words = [command]) {
  const specs = COMMANDS[command];
  if (!specs) return '';
  const parts = specs.map((_, i) => argSpec(command, i, words)).filter(Boolean)
    .map((s, i) => (i === active ? `<b>${esc(s.name)}</b>` : esc(s.name)));
  return active === -2 ? parts.join(' ') : `<span class="mono">${esc(command)}</span> ${parts.join(' ')}`;
}

function consoleRender() {
  const input = $('#cmd'), box = $('#cmd-suggest'), use = $('#cmd-usage');
  if (!input || !box) return;
  const { items, usage: line } = consoleSuggest(input.value);
  consoleState.items = input.value ? items : [];
  if (consoleState.index >= consoleState.items.length) consoleState.index = -1;
  box.hidden = !consoleState.items.length;
  box.innerHTML = consoleState.items.map((it, i) => `<div class="cmd-item ${i === consoleState.index ? 'on' : ''}" data-i="${i}">
    <span class="mono">${esc(it.value)}</span>${it.hint ? `<span class="hint">${it.hint}</span>` : ''}</div>`).join('');
  use.innerHTML = line ? `Syntaxe : ${line}` : '';
}

function consoleAccept(i) {
  const input = $('#cmd'), item = (consoleState.items || [])[i];
  if (!input || !item) return;
  const words = input.value.split(' ');
  words[words.length - 1] = item.value;
  input.value = `${words.join(' ')} `;
  consoleState.index = -1;
  consoleRender();
  input.focus();
}

document.addEventListener('input', (e) => {
  if (e.target.id !== 'cmd') return;
  consoleState.index = -1;
  consoleState.historyPos = -1;
  consoleRender();
});

document.addEventListener('focusin', (e) => { if (e.target.id === 'cmd') consoleRefresh().then(consoleRender); });

document.addEventListener('keydown', (e) => {
  if (e.target.id !== 'cmd') return;
  const items = consoleState.items || [];
  const open = !$('#cmd-suggest').hidden && items.length;
  if (e.key === 'Tab' && open) {
    e.preventDefault();
    consoleAccept(consoleState.index >= 0 ? consoleState.index : 0);
  } else if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && open) {
    e.preventDefault();
    let i = consoleState.index + (e.key === 'ArrowDown' ? 1 : -1);     // -1 = aucune suggestion choisie
    if (i >= items.length) i = -1;
    if (i < -1) i = items.length - 1;
    consoleState.index = i;
    consoleRender();
  } else if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {          // historique des commandes
    const h = consoleState.history;
    if (!h.length) return;
    e.preventDefault();
    const pos = consoleState.historyPos === -1 ? h.length : consoleState.historyPos;
    const next = Math.min(h.length, Math.max(0, pos + (e.key === 'ArrowUp' ? -1 : 1)));
    consoleState.historyPos = next === h.length ? -1 : next;
    e.target.value = next === h.length ? '' : h[next];
    $('#cmd-suggest').hidden = true;
  } else if (e.key === 'Enter' && open && consoleState.index >= 0) {   // flèches + Entrée : choisir la suggestion
    e.preventDefault();
    consoleAccept(consoleState.index);
  } else if (e.key === 'Escape') {
    $('#cmd-suggest').hidden = true;
  }
});

document.addEventListener('mousedown', (e) => {
  const item = e.target.closest?.('.cmd-item');
  if (!item) return;
  e.preventDefault();                                   // garde le focus dans le champ
  consoleAccept(Number(item.dataset.i));
});

// Liste de toutes les commandes disponibles sur ce serveur (mods et plugins d'abord).
ACTIONS['cmd-list'] = async () => {
  const box = $('#cmd-list');
  if (!box) return;
  if (!box.hidden) { box.hidden = true; return; }
  box.hidden = false;
  box.innerHTML = '<div class="empty">Chargement des commandes du serveur…</div>';
  await consoleRefresh();
  if (!$('#cmd-list')) return;
  const mods = consoleState.extra.filter((n) => !VANILLA.has(n));
  const vanilla = [...new Set([...Object.keys(COMMANDS), ...consoleState.extra.filter((n) => VANILLA.has(n))])].sort();
  const row = (name, hint) => `<button type="button" class="cmd-row" data-act="cmd-pick" data-cmd="${esc(name)}">
    <span class="mono">${esc(name)}</span><span class="hint">${hint}</span></button>`;
  box.innerHTML = `
    <div class="cmd-list-head"><b>Mods et plugins</b> <span class="hint">(${mods.length})</span></div>
    ${mods.length ? mods.map((n) => row(n, esc(rootUsage(n)))).join('')
      : '<div class="empty">Aucune commande de mod ou de plugin trouvée. Le serveur doit être démarré.</div>'}
    <div class="cmd-list-head" style="margin-top:12px"><b>Minecraft</b> <span class="hint">(${vanilla.length})</span></div>
    ${vanilla.map((n) => row(n, COMMANDS[n] ? usage(n) : esc(rootUsage(n)))).join('')}`;
};

ACTIONS['cmd-pick'] = (btn) => {
  const input = $('#cmd');
  input.value = `${btn.dataset.cmd} `;
  input.focus();
  consoleRender();
  if (!COMMANDS[btn.dataset.cmd]) loadDetails(btn.dataset.cmd);
};

// Appelé par app.js après l'envoi d'une commande.
function consoleSent(command) {
  const h = consoleState.history;
  if (h[h.length - 1] !== command) h.push(command);
  if (h.length > 50) h.shift();
  consoleState.historyPos = -1;
  consoleState.index = -1;
  consoleRender();
  if (/^(op|deop|kick|ban|pardon)\b/.test(command)) consoleRefresh(true);
}
