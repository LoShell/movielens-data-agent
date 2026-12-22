"""Controlled Standard/PTC experiment runner using the same single-genre tools."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.request

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')

from iteration4 import ROOT, GENRES, evaluate, save_json


def prompt(kind, batch):
    scope = ('依次对以下十种类型的偏好用户进行分析：' + '、'.join(GENRES) + '。对每种类型独立执行单类工具一次。'
             if batch else '这是单类型专项任务，分析对象只有 Action 偏好用户。仅对 Action 执行单类工具一次。')
    specific = ('报告推荐维数、压缩比例、累计解释方差、验证近邻保留率、验证重构 RMSE、'
                '测试近邻保留率、测试重构 RMSE、验收状态及最差抽查用户的保留数。'
                if kind == 'pca' else
                '报告选定 K、验证与测试平均轮廓系数、测试平均平方簇心距离、最差抽查用户的轮廓系数。')
    if kind == 'kmeans' and not batch:
        specific += '另报告各簇人数、占比和排名前三的偏好类型及权重。'
    summary_scope = '最后按指定的十种类型顺序汇总' if batch else '完成 Action 分析后汇总'
    anomalies = '异常类型说明原因，不得跳过。' if batch else '若分析失败，说明原因。'
    return (f'请完成迭代四的{kind}分析。{scope}'
            '使用工具预置的统一画像、划分和算法参数，保留所有完整报告和核查明细。'
            + summary_scope + '拟合、验证和测试人数、抽查人数、'
            '风险人数以及最差抽查用户。明确区分全测试集统计和抽查统计。'
            + anomalies + specific + ('最终输出每类一行的简洁汇总表。' if batch else ''))


def business_schema(kind, batch):
    return {'type': 'function', 'function': {'name': 'evaluate_' + kind,
            'description': 'Evaluate exactly one genre, save all details, return its complete report.',
            'parameters': {'type': 'object', 'properties': {'genre': {'type': 'string', 'enum': GENRES if batch else ['Action']}},
                           'required': ['genre'], 'additionalProperties': False}}}


class Runner:
    def __init__(self, kind, mode, batch, output, prepared, model, base_url):
        self.kind, self.mode, self.batch = kind, mode, batch
        self.output, self.prepared = output.resolve(), prepared.resolve()
        self.model, self.base_url = model, base_url.rstrip('/')
        self.output.mkdir(parents=True, exist_ok=False)
        self.trace, self.calls, self.usages = [], [], []

    def api(self, messages, tools):
        body = {'model': self.model, 'messages': messages, 'tools': tools,
                'temperature': .1, 'max_tokens': 4096, 'stream': False}
        key = os.environ.get('LLM_API_KEY') or os.environ.get('DEEPSEEK_API_KEY')
        if not key:
            raise ValueError('Configure LLM_API_KEY locally before running paid experiments')
        request = urllib.request.Request(self.base_url + '/chat/completions',
                    data=json.dumps(body).encode(), headers={
                    'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'})
        with urllib.request.urlopen(request, timeout=180) as response:
            result = json.load(response)
        self.trace.append({'request': body, 'response': result})
        save_json(self.output / 'trace.json', self.trace)
        usage = result.get('usage')
        if not usage or any(k not in usage for k in ('prompt_tokens', 'completion_tokens', 'total_tokens')):
            raise ValueError('API usage missing, cannot measure this run')
        self.usages.append(usage)
        choice = result['choices'][0]
        if choice.get('finish_reason') == 'length':
            raise ValueError('Model response truncated; see trace.json')
        return choice['message']

    def standard(self, name, arguments):
        if name != 'evaluate_' + self.kind:
            raise ValueError('Unexpected tool')
        genre = arguments.get('genre')
        expected = GENRES if self.batch else ['Action']
        pending = expected[len(self.calls):]
        if not pending or genre != pending[0]:
            return {'toolError': 'INVALID_GENRE_REQUEST', 'genre': genre,
                    'message': 'No analysis executed. Complete pending genres in order, then answer.',
                    'pendingGenres': pending}
        directory = self.output / 'business' / f'{len(self.calls):02d}-{genre}'
        result = evaluate(self.kind, genre, self.prepared, directory)
        self.calls.append({'genre': genre, 'report': str(directory / 'report.json')})
        return result

    def ptc(self, source):
        # The program runs with the current account, intended only for trusted local experiments.
        # No API key is passed into its environment. This is not an untrusted-code sandbox.
        bridge = Path(__file__).with_name('iteration4.py')
        call_log = self.output / 'ptc-business-calls.jsonl'
        preamble = '''import {spawnSync} from 'node:child_process';
import {appendFileSync, readFileSync} from 'node:fs';
const config = CONFIG;
const cached = new Map(Object.entries(config.completed));
async function evaluate(genre: string) {
  if (!config.genres.includes(genre)) throw Error('Invalid genre');
  if (cached.has(genre)) {
    appendFileSync(config.accessLog, JSON.stringify({genre, cached:true})+'\\n');
    return JSON.parse(readFileSync(cached.get(genre), 'utf8'));
  }
  const directory = config.output + '/business/' + genre;
  const args = [config.bridge, config.kind, '--genre', genre, '--prepared', config.prepared, '--output', directory];
  const result = spawnSync(config.python, args, {encoding:'utf8', env:{...process.env, PYTHONIOENCODING:'utf-8'}});
  appendFileSync(config.log, JSON.stringify({genre, report:directory+'/report.json', exitCode:result.status})+'\\n');
  if (result.status !== 0) throw Error(result.stderr);
  cached.set(genre, directory+'/report.json');
  appendFileSync(config.accessLog, JSON.stringify({genre, cached:false})+'\\n');
  return JSON.parse(result.stdout);
}
// Project the program output before it crosses the model boundary.
function compactRow(r: any) {
  const {genre, kind, status, counts, sampleCount, worstSample} = r;
  const {fit, validation, test} = counts;
  const base = {genre, kind, status, counts: {fit, validation, test}};
  if (status !== 'succeeded') return {...base, reason: r.reason};
  const {userId, retainedCount, silhouette} = worstSample;
  if (kind === 'pca') {
    const {dimension, compressionRatio, testRetention, testRMSE, acceptance,
           fallbackCandidateCount, allTestFallbackCandidateCount} = r;
    const selected = dimension === 18
      ? {variance: null, validationRetention: 1, validationRMSE: 0}
      : (r.candidates?.find(c => c.dimension === dimension) ?? r.validation);
    const {variance, validationRetention, validationRMSE} = selected;
    return {...base, dimension, compressionRatio, testRetention, testRMSE, acceptance,
            fallbackCandidateCount, allTestFallbackCandidateCount, sampleCount,
            validation: {variance, validationRetention, validationRMSE},
            worstSample: {userId, retainedCount}};
  }
  const {k, validationSilhouette, testSilhouette, meanSquaredCenterDistance,
         needsReviewCount, allTestNeedsReviewCount} = r;
  const clusters = config.batch ? undefined : r.clusters.map(c => ({
    cluster: c.cluster, testCount: c.testCount, testShare: c.testShare,
    preferences: c.preferences.map(({genre, weight}) => ({genre, weight}))
  }));
  return {...base, k, validationSilhouette, testSilhouette, meanSquaredCenterDistance,
          needsReviewCount, allTestNeedsReviewCount, sampleCount, clusters,
          worstSample: {userId, silhouette}};
}
const tools = {evaluate, summarize: compactRow};
'''
        configuration = {'batch': self.batch, 'genres': GENRES if self.batch else ['Action'], 'output': str(self.output),
                         'bridge': str(bridge), 'kind': self.kind, 'python': sys.executable,
                         'prepared': str(self.prepared), 'log': str(call_log),
                         'accessLog': str(self.output / 'ptc-report-access.jsonl'),
                         'completed': {c['genre']: c['report'] for c in self.calls if c.get('exitCode') == 0}}
        program = self.output / f'program-{len(list(self.output.glob("program-*.mts")))+1:02d}.mts'
        program.write_text(preamble.replace('CONFIG', json.dumps(configuration)) + '\n' + source, encoding='utf-8')
        environment = {k: v for k, v in os.environ.items()
                       if 'KEY' not in k.upper() and 'TOKEN' not in k.upper()}
        try:
            result = subprocess.run(['node', str(program)], capture_output=True, encoding='utf-8',
                                    env=environment, timeout=600)
        finally:
            if call_log.exists():
                self.calls = [json.loads(line) for line in call_log.read_text(encoding='utf-8').splitlines()]
        if result.returncode:
            raise ValueError('PTC program failed: ' + result.stderr)
        # Preserve raw output locally. Reapply the same idempotent projection even
        # if generated code printed a full report instead of calling summarize.
        program.with_suffix('.stdout').write_text(result.stdout, encoding='utf-8')
        program.with_suffix('.stderr').write_text(result.stderr, encoding='utf-8')
        projector = self.output / 'project-summary.mts'
        projector.write_text(preamble.replace('CONFIG', json.dumps(configuration)) + """
const value = JSON.parse(readFileSync(0, 'utf8'));
const rows = Array.isArray(value) ? value : [value];
console.log(JSON.stringify(rows.map(compactRow)));
""", encoding='utf-8')
        projected = subprocess.run(['node', str(projector)], input=result.stdout, capture_output=True,
                                   encoding='utf-8', env=environment, timeout=30)
        if projected.returncode:
            raise ValueError(f'Invalid PTC summary; inspect {program.with_suffix(".stdout")}')
        return {'stdout': projected.stdout, 'stderr': ''}

    def run(self):
        started = time.monotonic()
        user_prompt = prompt(self.kind, self.batch)
        expected = GENRES if self.batch else ['Action']
        common = ('You perform reproducible MovieLens analysis. Execute exactly these genres in this order: '
                  + json.dumps(expected) + '. This is the complete requested scope. Each requires one business analysis. '
                  'Use saved reports as evidence. Never invent results. Return a concise summary.')
        if self.mode == 'standard':
            system = common + ' Call the single-genre business tool directly and receive complete reports.'
            schemas = [business_schema(self.kind, self.batch)]
        else:
            system = common + (' Use run_typescript to execute a TypeScript program. '
                     'Use exactly this pattern with the requested genres in order: '
                     'const rows = []; for (const genre of genres) { '
                     'const report = await tools.evaluate(genre); rows.push(tools.summarize(report)); } '
                     'console.log(JSON.stringify(rows)); '
                     'Define genres as the literal array from the task, even for Action alone. '
                     'tools.evaluate saves and returns the complete single-genre report. '
                     'tools.summarize projects it to all required metrics, including the selected validation '
                     'metrics and compact worst sample. Do not print raw reports or other text. '
                     'Risk counts do not mean an automatic fallback was executed. '
                     'Do not access files, network, child processes, or environment yourself. '
                     'Output raw TypeScript without markdown fences in the code argument.')
            schemas = [{'type': 'function', 'function': {'name': 'run_typescript',
                'description': 'Run TypeScript, receive only the printed summary.',
                'parameters': {'type': 'object', 'properties': {'code': {'type': 'string'}},
                               'required': ['code'], 'additionalProperties': False}}}]
        messages = [{'role': 'system', 'content': system}, {'role': 'user', 'content': user_prompt}]
        status, error = 'failed', None
        try:
            for _ in range(24):
                message = self.api(messages, schemas)
                messages.append(message)
                calls = message.get('tool_calls') or []
                if not calls:
                    expected = GENRES if self.batch else ['Action']
                    if [c['genre'] for c in self.calls] != expected:
                        raise ValueError('Missing, repeated, or incorrectly ordered business calls')
                    if not (message.get('content') or '').strip():
                        raise ValueError('Model finished without summary')
                    status = 'succeeded'
                    break
                for call in calls:
                    args = json.loads(call['function']['arguments'])
                    if self.mode == 'ptc' and call['function']['name'] != 'run_typescript':
                        raise ValueError('Unexpected PTC tool')
                    result = (self.standard(call['function']['name'], args) if self.mode == 'standard'
                              else self.ptc(args['code']))
                    messages.append({'role': 'tool', 'tool_call_id': call['id'],
                                     'content': json.dumps(result, ensure_ascii=False)})
            else:
                raise ValueError('Model request limit exceeded')
        except Exception as exception:
            error = str(exception)
        finally:
            source_hashes = {name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
                             for name in ('iteration4.py', 'iteration4_harness.py', 'experiment.py')}
            result = {'status': status, 'error': error, 'kind': self.kind, 'mode': self.mode,
                      'batch': self.batch, 'prompt': user_prompt, 'model': self.model,
                      'baseUrl': self.base_url, 'temperature': .1, 'maxTokens': 4096,
                      'inputTokens': sum(u['prompt_tokens'] for u in self.usages),
                      'outputTokens': sum(u['completion_tokens'] for u in self.usages),
                      'totalTokens': sum(u['total_tokens'] for u in self.usages),
                      'usage': self.usages, 'modelRequests': len(self.trace),
                      'businessCalls': self.calls, 'actualToolCalls': len(self.calls),
                      'durationSeconds': time.monotonic()-started, 'sourceHashes': source_hashes,
                      'splitManifestHash': hashlib.sha256((self.prepared/'split-manifest.json').read_bytes()).hexdigest(),
                      'profilesHash': hashlib.sha256((self.prepared/'profiles.npz').read_bytes()).hexdigest()}
            save_json(self.output / 'result.json', result)
            save_json(self.output / 'messages.json', messages)
        return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--kind', choices=('pca', 'kmeans'), required=True)
    parser.add_argument('--mode', choices=('standard', 'ptc'), required=True)
    parser.add_argument('--batch', action='store_true')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--prepared', type=Path, default=ROOT/'artifacts/iteration4/prepared')
    parser.add_argument('--model', default=os.environ.get('LLM_MODEL'))
    parser.add_argument('--base-url', default=os.environ.get('LLM_BASE_URL', 'https://api.deepseek.com'))
    args = parser.parse_args()
    if not args.model:
        parser.error('Set LLM_MODEL explicitly to a verified model name')
    runner = Runner(args.kind, args.mode, args.batch, args.output, args.prepared, args.model, args.base_url)
    result = runner.run()
    print(json.dumps(result, ensure_ascii=False))
    sys.exit(0 if result['status'] == 'succeeded' else 1)
