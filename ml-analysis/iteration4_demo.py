"""Local presentation runner. No arbitrary user program or free-form web prompt."""
import json
import os
from pathlib import Path
import re
import sys
import traceback

from iteration4 import ROOT, GENRES
from iteration4_harness import Runner, prompt
from iteration4_suite import audit_run


class Demo(Runner):
    def publish(self, **fields):
        self.state.update(fields)
        self.state.update(modelRequests=len(self.trace), genres=[c['genre'] for c in self.calls])
        tmp = self.output.parent / 'state.tmp'
        tmp.write_text(json.dumps(self.state, ensure_ascii=False), encoding='utf-8')
        tmp.replace(tmp.with_suffix('.json'))

    def api(self, messages, tools):
        if self.mode == 'ptc' and not self.trace:
            genres = GENRES if self.batch else ['Action']
            self.template = ('const genres = ' + json.dumps(genres) + ';\n'
                             'const rows = [];\nfor (const genre of genres) {\n'
                             '  const report = await tools.evaluate(genre);\n'
                             '  rows.push(tools.summarize(report));\n}\n'
                             'console.log(JSON.stringify(rows));')
            messages[0]['content'] += '\nFor this demo copy the EXACT code below as code argument:\n' + self.template
        self.publish(stage='等待模型响应')
        return super().api(messages, tools)

    def standard(self, name, arguments):
        self.publish(stage='执行单类分析')
        result = super().standard(name, arguments)
        self.publish(stage='完整报告回传', returned=result)
        return result

    def ptc(self, source):
        def normalize(text):
            return re.sub(r'[\s;]', '', text.replace("'", '"'))
        # Execute only our fixed local template, never arbitrary model output.
        if normalize(source) != normalize(self.template):
            self.publish(stage='程序不符合演示模板', generated=source)
            raise ValueError('Unexpected demo program')
        self.publish(stage='执行已校验的 TypeScript 模板', generated=source)
        result = super().ptc(self.template)
        self.publish(stage='摘要回传', returned=json.loads(result['stdout']))
        return result


def main(kind, mode, scope, folder):
    model = os.getenv('LLM_MODEL') or os.getenv('DEEPSEEK_MODEL') or 'deepseek-v4-flash'
    base = os.getenv('LLM_BASE_URL') or os.getenv('DEEPSEEK_BASE_URL') or 'https://api.deepseek.com'
    demo = Demo(kind, mode, scope == 'batch', Path(folder)/'run',
                ROOT/'artifacts/iteration4/prepared', model, base)
    demo.state = dict(status='running', prompt=prompt(kind, demo.batch), model=model)
    demo.publish(stage='检查实验环境')
    try:
        if not (os.getenv('LLM_API_KEY') or os.getenv('DEEPSEEK_API_KEY')):
            raise ValueError('Missing API key')
        for name in ('split-manifest.json', 'profiles.npz'):
            if not (demo.prepared/name).is_file():
                raise ValueError('Run iteration4.py prepare first')
        result = demo.run()
        audit_run(demo.output)
        messages = json.loads((demo.output/'messages.json').read_text(encoding='utf-8'))
        demo.publish(status='done', stage='单次审计通过', answer=messages[-1]['content'],
                     **{k: result[k] for k in ('inputTokens','outputTokens','totalTokens','durationSeconds')})
    except Exception:
        traceback.print_exc()
        demo.publish(status='failed', error='未通过执行或审计，请检查 demo.log 与 run/result.json')


if __name__ == '__main__':
    main(*sys.argv[1:])
