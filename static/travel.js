const $ = selector => document.querySelector(selector);
const chatMessages = $('#chatMessages');
const chatInput = $('#chatInput');
const welcomePrompt = chatInput.placeholder;
const sendBtn = $('#sendBtn');
const panel = $('#panel');
const edit = $('#edit');
const content = $('#panelContent');

let renderAnswer = (node, text) => { node.textContent = text; };
const rendererReady = import('./answer.js')
    .then(module => { renderAnswer = module.renderAnswer; })
    .catch(() => notify('回复暂以纯文本展示'));

const paths = {
    compass: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M17 7l-3 7-7 3 3-7z',
    history: 'M3 4v6h6M3 10a9 9 0 1 1 1 7M12 7v5l3.5 2.5',
    sliders: 'M3 7h4m5 0h9M3 17h9m5 0h4M12 7a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0M17 17a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0',
    pin: 'M20 10Q20 15 12 22Q4 15 4 10a8 8 0 1 1 16 0M15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
    calendar: 'M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2M7 3v4m10-4v4M3 10h18',
    users: 'M13 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M2 20v-1q0-5 7-5t7 5v1M16 4q6 4 0 8m2 3q4 1 4 5',
    send: 'M22 2L2 10l8 4 4 8zM10 14L22 2',
    spark: 'M10 4q1 8 8 9-7 1-8 9-1-8-8-9 7-1 8-9M18 1v7M14.5 4.5h7M20 17v4m-2-2h4',
    refresh: 'M21 4v6h-6M3 20v-6h6M3 9a9 9 0 0 1 17-1M21 15a9 9 0 0 1-17 1',
    close: 'M6 6l12 12M6 18L18 6',
    train: 'M5 15V6q0-3 3-3h8q3 0 3 3v9q0 3-3 3H8q-3 0-3-3M5 11h14M8 14h.5m7 0h.5M8 18l-3 3m11-3 3 3M5 7h14',
    plane: 'M3 15l7-6-6-5 2-1 9 3 4-3q3-1 2 2l-3 4 3 9-1 2-5-6-6 7-2-4z',
    car: 'M3 16v-4l2-2 2-5h10l2 5 2 2v5H3zM5 10h14M6 14h2m8 0h2M5 17v3m14-3v3',
    weather: 'M6 19a4 4 0 1 1 0-8 6 6 0 0 1 11-2 5 5 0 1 1 1 10zM4 8a4 4 0 0 1 5-4M3 3l1 1m8-3v1M1 7h1',
    ticket: 'M3 5h18v5a2 2 0 0 0 0 4v5H3v-5a2 2 0 0 0 0-4zM15 5v3m0 3v2m0 3v3',
    arrow: 'M5 19 19 5M6 5h13v13',
    chat: 'M3 19V6q0-2 2-2h14q2 0 2 2v10q0 2-2 2H8l-5 3zM7 9h10M7 13h6',
};

function icon(name) {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    const attrs = {class:'icon',viewBox:'0 0 24 24',fill:'none',stroke:'currentColor',
        'stroke-width':'1.8','stroke-linecap':'round','stroke-linejoin':'round','aria-hidden':'true'};
    for (const [key, value] of Object.entries(attrs)) svg.setAttribute(key, value);
    const path = document.createElementNS(svg.namespaceURI, 'path');
    path.setAttribute('d', paths[name]);
    svg.append(path);
    return svg;
}
for (const el of document.querySelectorAll('[data-icon]')) el.replaceWith(icon(el.dataset.icon));

function el(tag, text = '', className = '') {
    const node = document.createElement(tag);
    node.textContent = text;
    node.className = className;
    return node;
}
let toastTimer;
function notify(text) {
    const toast = $('#toast');
    clearTimeout(toastTimer);
    toast.textContent = text;
    toast.hidden = false;
    toastTimer = setTimeout(() => { toast.hidden = true; }, 2600);
}

const shortcuts = [
    ['train','查高铁','#168c78','帮我查一下高铁车次和二等座票价，出发地是'],
    ['plane','查机票','#327ec3','帮我比较一下航班和机票价格，出发地是'],
    ['weather','看天气','#d5862a','帮我查一下旅行期间的天气，给些穿衣建议。'],
    ['ticket','演唱会','#bb668e','帮我查一下演唱会的时间和票档，歌手是'],
    ['car','租车比价','#387cb1','帮我比较一下当地租车价格，优先考虑 SUV。'],
    ['users','跟团游','#8560b0','帮我找几个当地的跟团游产品，比较路线、天数和团费。'],
];
function draft(text) {
    if (chatInput.value.trim() && !confirm('要用这个问题替换当前草稿吗？')) return;
    chatInput.value = text;
    resizeInput();
    chatInput.focus();
    chatInput.setSelectionRange(text.length, text.length);
}
for (const [symbol,title,color,prompt] of shortcuts) {
    const button = el('button',title);
    button.prepend(icon(symbol));
    button.style.setProperty('--color',color);
    button.onclick = () => draft(prompt);
    $('#shortcuts').append(button);
}
const destinations = [
    ['chengdu','成都',[
        ['熊猫与美食','三天慢游，逛茶馆吃川菜','想去成都玩三天，看大熊猫、逛茶馆、吃地道川菜，帮我规划每天的路线。'],
        ['亲子轻松游','带孩子逛熊猫基地和博物馆','带孩子去成都玩两天，想去熊猫基地和博物馆，怎么安排更轻松？'],
        ['川西跟团游','从成都出发，比较周边路线','从成都出发，帮我比较周边三到五日跟团游的路线和价格。']]],
    ['dali','大理',[
        ['洱海自驾','环湖看风景，挑一辆合适的车','大理洱海环湖自驾两天，帮我安排沿途停靠点，比较租车价格。'],
        ['苍山徒步','上山前先看天气和穿搭','下周末想去大理苍山徒步，帮我查天气，推荐合适的路线和穿着。'],
        ['古城慢生活','留四天时间，逛古城看日落','帮我规划四天大理慢旅行，想去古城和洱海看日落，行程不要太赶。']]],
    ['shanghai','上海',[
        ['周末看演出','看场演唱会，顺游外滩夜景','想去上海看演唱会，再逛逛外滩，帮我安排一个周末的行程。'],
        ['城市漫步','从梧桐街区走到黄浦江边','上海一日游，想从梧桐街区走到黄浦江边，帮我规划步行路线。'],
        ['周边高铁游','两天一夜，坐高铁去杭州','帮我规划上海到杭州两天一夜的周末游，比较高铁车次和票价。']]],
];
let group = 0;
function renderIdeas() {
    const ideas = $('#ideas');
    ideas.replaceChildren();
    for (const [image,city,options] of destinations) {
        const [title,sub,prompt] = options[group];
        const card = el('button','','idea');
        const img = el('img');
        img.src = '/static/' + image + '.svg';
        img.alt = '';
        const caption = el('span','','caption');
        const name = el('b',city + ' · ' + title);
        name.append(icon('arrow'));
        caption.append(name,el('small',sub));
        card.append(img,caption);
        card.onclick = () => {
            draft(prompt);
            if (chatInput.value === prompt) setField('city','');
        };
        ideas.append(card);
    }
}
$('#shuffle').onclick = () => { group = (group + 1) % destinations[0][2].length; renderIdeas(); };
renderIdeas();

const fields = {};
const fieldInput = $('#fieldValue');
function setField(key,value) {
    fields[key] = value;
    const button = $('[data-field="'+key+'"]');
    button.querySelector('span').textContent = value ? value + (key === 'people' ? ' 人' : '') : button.dataset.label;
    button.classList.toggle('set',Boolean(value));
}
function resetFields() {
    for (const key of Object.keys(fields)) setField(key,'');
}
for (const button of document.querySelectorAll('[data-field]')) {
    button.dataset.label = button.textContent.trim();
    button.onclick = () => {
        const key = button.dataset.field;
        $('#editTitle').textContent = button.dataset.label;
        fieldInput.type = {people:'number',date:'date',city:'text'}[key];
        fieldInput.min = key === 'people' ? '1' : '';
        fieldInput.maxLength = 40;
        fieldInput.placeholder = key === 'city' ? '输入目的地，如成都' : '请输入人数';
        fieldInput.value = fields[key] || '';
        edit.dataset.key = key;
        edit.showModal();
        fieldInput.focus();
    };
}
edit.querySelector('form').onsubmit = () => setField(edit.dataset.key,fieldInput.value.trim());
$('#resetField').onclick = () => {setField(edit.dataset.key,''); edit.close();};
for (const d of [edit,panel]) {
    d.querySelector('.close').onclick = () => d.close();
    d.addEventListener('click', e => {
        const bounds = d.getBoundingClientRect();
        if (e.target === d && (e.clientX < bounds.left || e.clientX > bounds.right ||
            e.clientY < bounds.top || e.clientY > bounds.bottom)) d.close();
    });
}

function resizeInput() {
    chatInput.style.height = 'auto';
    chatInput.style.height = Math.min(chatInput.scrollHeight,138)+'px';
}
chatInput.oninput = resizeInput;
chatInput.addEventListener('keydown', e => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
        e.preventDefault();
        sendMessage();
    }
});
sendBtn.onclick = sendMessage;
function showChat(active) {
    document.body.classList.toggle('in-chat',active);
    $('#resume').hidden = active || !chatMessages.childElementCount;
    chatInput.rows = active ? 1 : 2;
    chatInput.placeholder = active ? '继续聊聊你的行程…' : welcomePrompt;
    resizeInput();
    window.scrollTo(0,0);
}
$('#home').onclick = () => showChat(false);
$('#resume').onclick = () => showChat(true);

function addMessage(role, text) {
    const message = el('article','','message '+role);
    if (role === 'assistant') {
        const label = el('div', $('.brand').textContent.trim(), 'assistant-label');
        label.prepend($('.brand img').cloneNode());
        message.append(label);
    }
    const bubble = el('div',text,'message-bubble');
    message.append(bubble);
    chatMessages.append(message);
    chatMessages.scrollTop = chatMessages.scrollHeight;
    return bubble;
}
function showTyping() {
    addMessage('assistant','正在整理你的旅行信息').id = 'typingIndicator';
}
function hideTyping() {
    $('#typingIndicator')?.closest('article').remove();
}

async function sendMessage() {
    if (sendBtn.disabled) return;
    const question = chatInput.value.trim();
    const details = [...document.querySelectorAll('[data-field].set')].map(b => b.dataset.label + '：' + fields[b.dataset.field]);
    if (!question && !fields.city) {
        chatInput.focus();
        notify('请输入旅行问题或选择目的地');
        return;
    }
    const text = [question || '帮我规划一次旅行', ...details].join('\n');
    resetFields();
    showChat(true);

    chatInput.value = '';
    resizeInput();
    sendBtn.disabled = true;
    addMessage('user', text);
    showTyping();

    let fullText = '';
    let frame = null;
    let bubble;
    function paint(streaming) {
        frame = null;
        const follow = chatMessages.scrollHeight - chatMessages.scrollTop - chatMessages.clientHeight < 40;
        renderAnswer(bubble, fullText || '（未收到回复）');
        bubble.classList.toggle('streaming', streaming);
        if (follow) chatMessages.scrollTop = chatMessages.scrollHeight;
    }
    try {
        const response = await fetch('/api/chat/stream', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ message: text })
        });

        if (!response.ok || !response.body) throw new Error('请求失败');
        await rendererReady;

        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';

        while (true) {
            const { done, value } = await reader.read();
            if (done) break;

            buffer += decoder.decode(value, { stream: true });
            const lines = buffer.split('\n');
            buffer = lines.pop() || '';

            for (const line of lines) {
                const trimmed = line.trim();
                if (!trimmed.startsWith('data: ')) continue;
                const data = trimmed.slice(6);
                if (data === '[DONE]') continue;

                const { chunk } = JSON.parse(data);
                if (!chunk) continue;
                if (!bubble) {
                    hideTyping();
                    bubble = addMessage('assistant', '');
                }
                fullText += chunk;
                if (frame === null) frame = requestAnimationFrame(() => paint(true));
            }
        }

    } catch (err) {
        fullText += fullText ? '\n\n（回复中断，请重试）' : '请求失败，请检查网络连接。';
    } finally {
        cancelAnimationFrame(frame);
        hideTyping();
        if (!bubble) bubble = addMessage('assistant', '');
        paint(false);
        sendBtn.disabled = false;
        if (!panel.open && !edit.open && innerWidth > 760) chatInput.focus();
    }


}

async function api(path, body) {
    const response = await fetch('/api/'+path, body === undefined ? {} : {
        method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),
    });
    if (!response.ok) throw new Error('请求失败');
    const result = await response.json();
    if (result.status !== 'success') throw new Error('服务暂不可用');
    return result.data;
}
function detail(title,body) {
    const row = el('details');
    row.append(el('summary',title),body);
    return row;
}
function renderAgents(cards) {
    const names = {WeatherQueryAssistant:'天气助手',TicketAssistant:'票务助手',TripAssistant:'行程管家'};
    const descriptions = {
        WeatherQueryAssistant:'查目的地单日或多日天气，安排出游时间和穿着。',
        TicketAssistant:'比较火车票、机票和演唱会票档，看看时间能否衔接。',
        TripAssistant:'按预算挑选租车方案、跟团路线和旅行保险。',
    };
    content.append(el('p','我可以根据天气、交通和你的偏好规划行程。票务、租车和跟团预订仅供模拟。'));
    for (const agent of cards) {
        const card = el('div','','agent-card');
        const skills = el('div');
        for (const skill of agent.skills) skills.append(el('p',skill.replace(/^[a-z ]+: /i,'')));
        card.append(el('small',agent.status),el('b',names[agent.name] || agent.name),
            el('p',descriptions[agent.name] || agent.description),detail('查看全部功能',skills));
        content.append(card);
    }
}
function renderHistory(memory) {
    const types = {weather:'天气',train:'火车票',flight:'机票',concert:'演唱会',
        car_rental:'租车',tour_group:'跟团游',insurance:'旅行保险',attraction:'景点推荐'};
    content.append(el('h3','最近对话'));
    if (!memory.short_term_messages.length) content.append(el('p','还没有对话，试试从首页的旅行灵感开始。'));
    for (const msg of [...memory.short_term_messages].reverse()) {
        const body = el('div');
        if (['助手','assistant'].includes(msg.role)) renderAnswer(body,msg.content || '（无内容）');
        else body.textContent = msg.content;
        const heading = msg.role+' · '+msg.timestamp;
        const row = detail(heading,body);
        const preview = el('p',body.textContent.trim().split('\n')[0],'preview');
        row.querySelector('summary').append(preview);
        content.append(row);
    }
    content.append(el('h3','当前任务'));
    const entries = Object.entries(memory.current_task);
    if (!entries.length) content.append(el('p','暂无任务'));
    for (const [key,value] of entries) {
        const label = {type:'类型', query:'需求'}[key] || key;
        content.append(el('p',label+' · '+(key === 'type' ? types[value] || value : value)));
    }
    content.append(el('h3','最近查询'));
    if (!memory.entity_history.length) content.append(el('p','暂无查询记录'));
    for (const item of memory.entity_history) {
        const body = el('div');
        renderAnswer(body,item.query);
        content.append(detail((types[item.type] || item.type)+' · '+item.timestamp,body));
    }
    const clear = el('button','清空全部记忆','danger');
    clear.onclick = async () => {
        if (sendBtn.disabled) return alert('请等本次回答结束后再清空记忆。');
        if (!confirm('这将删除全部对话、查询记录和旅行偏好，且无法恢复。确定清空吗？')) return;
        clear.disabled = true;
        try {
            await api('memory/clear',{});
            chatMessages.replaceChildren();
            panel.close();
            showChat(false);
            notify('记忆已清空');
        } catch {alert('未能清空记忆，请重试。');}
        finally {clear.disabled = false;}
    };
    content.append(clear);
}
function renderProfile(memory) {
    const rows = el('div');
    rows.id = 'profileEditor';
    const actions = el('div','','actions');
    const add = el('button','＋ 添加偏好');
    const save = el('button','保存偏好','primary');
    function addRow(key='',value='') {
        const row = el('div','','memory-item');
        const name = el('input','','profile-key');
        const input = el('input','','profile-value');
        name.placeholder = '如：座席';
        name.ariaLabel = '偏好名称';
        input.placeholder = '如：二等座';
        input.ariaLabel = '偏好内容';
        name.value = key;
        input.value = value;
        row.append(name,input);
        // 接口仅支持新增与更新，已保存的键名保持不变。
        if (key) name.readOnly = true;
        else {
            const remove = el('button');
            remove.ariaLabel = '移除此行';
            remove.append(icon('close'));
            remove.onclick = () => row.remove();
            row.append(remove);
        }
        rows.append(row);
        return name;
    }
    for (const [name,value] of Object.entries(memory.user_profile)) addRow(name,value);
    if (!rows.children.length) addRow();
    add.onclick = () => addRow().focus();
    save.onclick = async () => {
        const profile = Object.create(null);
        for (const row of rows.children) {
            const key = row.children[0].value.trim();
            const value = row.children[1].value.trim();
            if (!key && !value) continue;
            if (!key || !value || key in profile) return alert('请填写完整的偏好，名称不要重复。');
            profile[key] = value;
        }
        if (!Object.keys(profile).length) return alert('请先添加一项偏好。');
        save.disabled = true;
        try {
            await api('memory/profile',{profile});
            panel.close();
            notify('已保存旅行偏好');
        } catch {alert('保存失败，请重试。');}
        finally {save.disabled = false;}
    };
    actions.append(add,save);
    content.append(el('p','添加或修改常用的座席、预算、饮食等偏好，方便下次规划行程。'),rows,actions);
}

let requestId = 0;
for (const button of document.querySelectorAll('[data-panel]')) {
    button.onclick = async () => {
        const id = ++requestId;
        const key = button.dataset.panel;
        $('#panelTitle').textContent = button.ariaLabel;
        content.textContent = '加载中…';
        panel.showModal();
        panel.scrollTop = 0;
        try {
            const data = await api(key === 'agents' ? 'agents' : 'memory');
            await rendererReady;
            if (id !== requestId || !panel.open) return;
            content.replaceChildren();
            const render = {agents:renderAgents,history:renderHistory,profile:renderProfile};
            render[key](data);
        } catch {
            if (id === requestId) content.textContent = '暂时无法加载，请稍后再试。';
        }
    };
}
