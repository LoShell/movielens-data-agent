let graphReady = false;
const graphValue = id => document.querySelector(`#graph${id}`).value.trim();
function graphTools() {
    const algorithm = graphValue('Algorithm');
    if (algorithm === 'auto') return [];
    const pairs = {recommendation:['content','item_cf'], community:['modularity','similarity_kmeans'], links:['pagerank','topic_pagerank']};
    return (pairs[algorithm] || [algorithm]).map(a => `graph_${a}`);
}
function buildGraphPrompt() {
    const tools = graphTools();
    if (graphValue('Algorithm') === 'auto') {
        const question=elements.prompt.value.trim();
        if (!question) throw new Error('请描述你想分析的问题，例如：给用户31推荐10部电影并解释原因');
        if (!graphReady) throw new Error('图谱尚不可用，请先检查或构建知识图谱');
        return `迭代三自然语言分析。使用已登记数据版本 ${cleanVersion}。由你识别任务、选择已注册工具并提取参数；缺少必要信息时明确说明，不能猜测目标。用户未指定算法时按任务要求调用两种算法对照。用户问题：${question}`;
    }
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
        const title=graphNode('strong',graphReady ? '知识图谱已就绪' : '知识图谱暂不可用');el.append(title);
        if(graphReady){const d=result.data, stats=graphNode('div',undefined,'graph-stats');
            [['用户',d.entities.user],['电影',d.entities.movie],['类型',d.entities.genre],['训练评分',d.relations.RATED]].forEach(([label,value])=>{const n=graphNode('div');n.append(graphNode('strong',Number(value).toLocaleString('zh-CN')),graphNode('span',label));stats.append(n);});el.append(stats);
            const info=graphNode('p',`版本 ${d.graphVersion} · 训练截止 ${new Date(d.trainingCutoff*1000).toISOString().slice(0,10)} · 画像覆盖 ${d.coverage.profileUsers} / ${d.coverage.users} 位用户`,'graph-muted');el.append(graphDetails('数据来源与校验信息',info));
        }else el.append(graphNode('p',result.message || '请检查图谱状态'));

    } catch (error) { graphReady=false; el.textContent=`图谱状态检查失败：${error.message}`; }
}
const graphNames = {content:'基于内容推荐',item_cf:'协同过滤推荐',modularity:'模块度社区发现',similarity_kmeans:'相似度聚类',pagerank:'PageRank',topic_pagerank:'主题 PageRank'};
const graphNode = (tag, text, cls) => { const node=document.createElement(tag); if(text!==undefined) node.textContent=text; if(cls) node.className=cls; return node; };
const graphNumber = value => typeof value==='number' ? value.toFixed(4) : '—';
function graphDetails(title, content) { const d=graphNode('details',undefined,'graph-details'); d.append(graphNode('summary',title),content); return d; }
function graphTable(headers, rows) {
    const wrap=graphNode('div',undefined,'graph-table-wrap'), table=graphNode('table'),head=graphNode('thead'),body=graphNode('tbody'),tr=graphNode('tr');
    headers.forEach(h=>tr.append(graphNode('th',h)));head.append(tr);
    rows.forEach(row=>{const tr=graphNode('tr');row.forEach(v=>tr.append(graphNode('td',v)));body.append(tr);});table.append(head,body);wrap.append(table);return wrap;
}
function renderGraphResults(task, entries) {
    const container=elements.mlResultContent;
    container.querySelector('.eyebrow').textContent='ITERATION 3 · KNOWLEDGE GRAPH';
    container.querySelector('h2').textContent='图谱分析结果';
    const results=entries.map(e=>e.result);
    elements.mlResultSummary.textContent=`已完成 ${results.length} 个工具调用。${results.map(r=>graphNames[r.algorithm] || '图谱校验').join(' / ')}。下方可查看结果、算法对照与关系证据。`;
    elements.mlResultSummary.classList.remove('collapsed'); elements.toggleMlSummary.classList.add('hidden');
    container.querySelectorAll('.graph-agent-detail').forEach(n=>n.remove());
    const explanation=graphNode('div'); explanation.className='markdown-body'; explanation.innerHTML=renderMarkdown(task.summary || '暂无额外解释');
    const detail=graphDetails('查看 Agent 完整解释',explanation);detail.classList.add('graph-agent-detail');elements.mlResultSummary.parentElement.append(detail);
    elements.mlProvenance.textContent=`所有结果基于图谱 ${results[0].graphVersion} · 仅使用训练期关系`;
    elements.mlResultCards.replaceChildren();
    const comparison=graphNode('section',undefined,'graph-comparison');comparison.append(graphNode('h3','算法对照'));
    const columns=[['算法',r=>graphNames[r.algorithm] || '图谱'],['返回 / 社区数',r=>r.results?.length ?? r.communities?.length ?? '—']];
    if(results.some(r=>r.metrics?.offlineRanking)) columns.push(['测试 NDCG@10',r=>graphNumber(r.metrics?.offlineRanking?.test?.ndcgAt10)]);
    if(results.some(r=>r.metrics?.modularity!==undefined)) columns.push(['模块度',r=>graphNumber(r.metrics?.modularity)]);
    if(results.some(r=>r.metrics?.residualL1!==undefined)) columns.push(['收敛残差',r=>r.metrics?.residualL1?.toExponential(2) ?? '—']);
    columns.push(['运行耗时',r=>r.resources ? `${r.resources.wallSeconds.toFixed(1)} 秒` : '—']);
    comparison.append(graphTable(columns.map(c=>c[0]),results.map(r=>columns.map(c=>c[1](r)))));
    if(results.some(r=>r.kind==='recommendation')) comparison.append(graphNode('p','不同算法的推荐分数口径不同，不直接比较分值大小；离线评价采用固定用户子集。','graph-muted'));
    elements.mlResultCards.append(comparison);
    results.forEach(result=>{
        const card=graphNode('article',undefined,'ml-result-card graph-result-card');
        const header=graphNode('header',undefined,'graph-card-header');header.append(graphNode('h3',graphNames[result.algorithm] || '知识图谱'),graphNode('span','执行成功','graph-pill'));card.append(header);
        if(result.scoreMeaning) card.append(graphNode('p','排名表示图中的网络重要性，不代表电影质量或用户喜好。','graph-muted'));
        const list=graphNode('ol',undefined,'graph-movie-list');
        (result.results || []).forEach((movie,i)=>{
            const row=graphNode('li',undefined,'graph-movie');const head=graphNode('div',undefined,'graph-movie-heading');
            head.append(graphNode('span',String(i+1).padStart(2,'0'),'graph-rank'),graphNode('h4',movie.title),graphNode('span',graphNumber(movie.score),'graph-score'));row.append(head);
            row.append(graphNode('p',`电影 #${movie.movieId} · ${(movie.genres || []).join(' / ')}`,'graph-muted'));
            if(movie.evidence?.length){const evidence=graphNode('div');movie.evidence.forEach(e=>evidence.append(graphNode('p',`历史电影 #${e.historyMovieId}：用户评分 ${e.rating} / 5；关系强度 ${graphNumber(e.relationshipStrength)}${e.sharedGenres?.length ? '；共同类型 '+e.sharedGenres.join('、') : ''}`)));row.append(graphDetails(`推荐依据 · ${movie.evidence.length} 条图谱证据`,evidence));}
            list.append(row);
        });card.append(list);
        (result.communities || []).forEach(c=>{const section=graphNode('section',undefined,'graph-community');section.append(graphNode('h4',`社区 ${c.communityId} · ${c.size} 部电影`),graphNode('p',c.genres.map(g=>`${g[0]} (${g[1]})`).join(' · '),'graph-muted'),graphNode('p',c.representatives.map(m=>m.title).join(' / ')));card.append(section);});
        if(result.subgraph){card.append(graphNode('h4','代表性社区子图'),graphSubgraph(result.subgraph));}
        const metrics=graphNode('div');
        if(result.metrics?.offlineRanking) metrics.append(graphTable(['划分','用户数','Precision@10','Recall@10','NDCG@10'],Object.entries(result.metrics.offlineRanking).map(([split,m])=>[split==='test'?'测试集':'验证集',`${m.evaluatedUsers} / ${m.eligibleUsers}`,graphNumber(m.precisionAt10),graphNumber(m.recallAt10),graphNumber(m.ndcgAt10)])));
        const facts=Object.entries(result.metrics || {}).filter(([,v])=>typeof v!=='object');if(facts.length) metrics.append(graphTable(['指标','值'],facts.map(([k,v])=>[k,typeof v==='number'?graphNumber(v):v])));
        if(result.resources) metrics.append(graphNode('p',`耗时 ${result.resources.wallSeconds.toFixed(2)} 秒 · 投影存储 ${(result.resources.projectionBytes/1024).toFixed(1)} KB`));
        card.append(graphDetails('评价指标与运行开销',metrics));
        const pre=graphNode('pre',JSON.stringify(result,null,2));card.append(graphDetails('参数、版本及完整原始结果',pre));elements.mlResultCards.append(card);
    });
    elements.reportJson.textContent=JSON.stringify(task.result,null,2);elements.resultEmpty.classList.add('hidden');elements.resultContent.classList.add('hidden');container.classList.remove('hidden');refreshGraphStatus();
}
function graphSubgraph(graph) {
    const ns='http://www.w3.org/2000/svg', svg=document.createElementNS(ns,'svg'); svg.setAttribute('viewBox','0 0 640 420'); svg.setAttribute('role','img'); svg.setAttribute('aria-label','代表性电影子图，最多30个节点');
    const positions=new Map(graph.nodes.map((n,i)=>[n.movieId,[320+170*Math.cos(2*Math.PI*i/graph.nodes.length),210+170*Math.sin(2*Math.PI*i/graph.nodes.length)]]));
    graph.edges.forEach(e=>{const l=document.createElementNS(ns,'line'),a=positions.get(e.source),b=positions.get(e.target); l.setAttribute('x1',a[0]);l.setAttribute('y1',a[1]);l.setAttribute('x2',b[0]);l.setAttribute('y2',b[1]);l.setAttribute('stroke','#ccd5e4');svg.append(l);});
    graph.nodes.forEach(n=>{const [x,y]=positions.get(n.movieId),c=document.createElementNS(ns,'circle'),t=document.createElementNS(ns,'title'),label=document.createElementNS(ns,'text'); c.setAttribute('cx',x);c.setAttribute('cy',y);c.setAttribute('r',5);c.setAttribute('fill','#5364d8');t.textContent=n.title;c.append(t);label.setAttribute('x',x+6);label.setAttribute('y',y);label.setAttribute('font-size','10');label.textContent=n.movieId;svg.append(c,label);});
    return svg;
}
refreshGraphStatus();

if (!currentTask) selectTaskKind("graph");
