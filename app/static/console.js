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

const consoleState = { extra: [], players: [], playersAt: 0, helpFor: null, index: -1, history: [], historyPos: -1 };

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
    consoleState.helpFor = S.sel;
    const out = await run('help');
    const found = new Set();
    for (const m of out.matchAll(/(?:^|[\s\n])\/([a-z][a-z0-9_.-]*)(?=[\s:]|$)/gim)) found.add(m[1].toLowerCase());
    consoleState.extra = [...found].filter((n) => !(n in COMMANDS)).sort();
  }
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
    return {
      items: q || names.length < 60 ? names.slice(0, 40).map((n) => ({ value: n, hint: usage(n) })) : [],
      usage: names.length === 1 || COMMANDS[q] ? usage(COMMANDS[q] ? q : names[0], -1) : '',
    };
  }
  const command = words[0].toLowerCase();
  const index = words.length - 2;
  const spec = argSpec(command, index, words);
  const items = argValues(spec).filter((v) => v.toLowerCase().startsWith(current.toLowerCase()) && v !== current)
    .slice(0, 40).map((v) => ({ value: v, hint: '' }));
  return { items, usage: COMMANDS[command] ? usage(command, index, words) : '' };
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
