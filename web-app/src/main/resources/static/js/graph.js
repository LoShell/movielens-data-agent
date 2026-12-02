let graphReady = false;
const graphValue = id => document.querySelector(`#graph${id}`).value.trim();
function graphTools() {
    const algorithm = graphValue('Algorithm');
    const pairs = {recommendation:['content','item_cf'], community:['modularity','similarity_kmeans'], links:['pagerank','topic_pagerank']};
    return (pairs[algorithm] || [algorithm]).map(a => `graph_${a}`);
}
function buildGraphPrompt() {
    const tools = graphTools();
    if (!graphReady && !tools.some(t => t === 'graph_build' || t === 'graph_status')) throw new Error('知识图谱不可用，请先构建或检查图谱。');
    const input = {dataVersion: cleanVersion, count: positiveInteger('graphCount','返回数量',100), clusters: positiveInteger('graphClusters','社区数',30)};
    if (input.clusters < 2) throw new Error('社区数至少为2');
    for (const name of ['UserId','MovieId']) if (graphValue(name)) input[name[0].toLowerCase()+name.slice(1)] = positiveInteger(`graph${name}`,name);
    if (graphValue('Topic')) input.topic = graphValue('Topic');
    if (graphValue('Exclude')) input.exclude = userIds('graphExclude');
    if (tools.some(t => ['graph_content','graph_item_cf'].includes(t)) && !input.userId) throw new Error('推荐需要用户 ID');
    if (tools.includes('graph_topic_pagerank') && !input.topic && !input.movieId && !input.userId) throw new Error('主题排名需要主题、电影或用户');
    return `迭代三任务：依次调用 ${tools.join('、')}，全部使用同一知识图谱版本，工具输入 ${JSON.stringify(input)}。展示实际结果、证据、参数、评价和资源开销。${elements.prompt.value.trim()}`;
}
async function refreshGraphStatus() {
    const el = document.querySelector('#graphStatus');
    try {
        const response = await fetch('/api/graph/status');
        const result = await response.json(); graphReady = result.success === true;
        el.replaceChildren();
        const title = document.createElement('strong'); title.textContent = graphReady ? `图谱已校验：${result.data.graphVersion}` : `图谱不可用：${result.message || '检查失败'}`; el.append(title);
        if (graphReady) { const p = document.createElement('p'); p.textContent = `实体 ${JSON.stringify(result.data.entities)}；关系 ${JSON.stringify(result.data.relations)}；训练截止 ${new Date(result.data.trainingCutoff*1000).toISOString()}；覆盖 ${JSON.stringify(result.data.coverage)}；校验 ${JSON.stringify(result.data.validation)}`; el.append(p); }
    } catch (error) { graphReady=false; el.textContent=`图谱状态检查失败：${error.message}`; }
}
function renderGraphResults(task, entries) {
    elements.mlResultSummary.textContent = task.summary || '真实图谱计算结果';
    elements.mlProvenance.textContent = `图谱版本：${entries[0].result.graphVersion}`;
    elements.mlResultCards.replaceChildren();
    for (const {result} of entries) {
        const card = document.createElement('article'); card.className='ml-result-card';
        const line = (text, tag='p') => { const p=document.createElement(tag); p.textContent=text; card.append(p); };
        line(result.algorithm || '知识图谱','h3');
        line(`版本：${result.graphVersion}；参数：${JSON.stringify(result.parameters || {})}`);
        line(`评价指标：${JSON.stringify(result.metrics || result.validation)}；资源开销：${JSON.stringify(result.resources || {})}`);
        if (result.scoreMeaning) line(result.scoreMeaning);
        (result.results || []).forEach((movie,i) => { line(`${i+1}. ${movie.title}（${movie.movieId}） 分数 ${movie.score.toFixed(6)}`); if (movie.evidence) line(`图谱证据：${JSON.stringify(movie.evidence)}`); });
        (result.communities || []).forEach(c => line(`社区 ${c.communityId}：${c.size} 部电影；类型 ${JSON.stringify(c.genres)}；代表电影 ${c.representatives.map(m=>m.title).join('、')}`));
        if (result.subgraph) card.append(graphSubgraph(result.subgraph));
        const details=document.createElement('details'), summary=document.createElement('summary'), pre=document.createElement('pre'); summary.textContent='查看完整实际结果与证据'; pre.textContent=JSON.stringify(result,null,2); details.append(summary,pre); card.append(details);
        elements.mlResultCards.append(card);
    }
    elements.reportJson.textContent=JSON.stringify(task.result,null,2);
    elements.resultEmpty.classList.add('hidden'); elements.resultContent.classList.add('hidden'); elements.mlResultContent.classList.remove('hidden');
    refreshGraphStatus();
}
function graphSubgraph(graph) {
    const ns='http://www.w3.org/2000/svg', svg=document.createElementNS(ns,'svg'); svg.setAttribute('viewBox','0 0 640 420'); svg.setAttribute('role','img'); svg.setAttribute('aria-label','代表性电影子图，最多30个节点');
    const positions=new Map(graph.nodes.map((n,i)=>[n.movieId,[320+170*Math.cos(2*Math.PI*i/graph.nodes.length),210+170*Math.sin(2*Math.PI*i/graph.nodes.length)]]));
    graph.edges.forEach(e=>{const l=document.createElementNS(ns,'line'),a=positions.get(e.source),b=positions.get(e.target); l.setAttribute('x1',a[0]);l.setAttribute('y1',a[1]);l.setAttribute('x2',b[0]);l.setAttribute('y2',b[1]);l.setAttribute('stroke','#ccd5e4');svg.append(l);});
    graph.nodes.forEach(n=>{const [x,y]=positions.get(n.movieId),c=document.createElementNS(ns,'circle'),t=document.createElementNS(ns,'title'),label=document.createElementNS(ns,'text'); c.setAttribute('cx',x);c.setAttribute('cy',y);c.setAttribute('r',5);c.setAttribute('fill','#5364d8');t.textContent=n.title;c.append(t);label.setAttribute('x',x+6);label.setAttribute('y',y);label.setAttribute('font-size','10');label.textContent=n.movieId;svg.append(c,label);});
    return svg;
}
refreshGraphStatus();
