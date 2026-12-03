"""Run the same pipeline as the app on a local UTF-8 document."""
import argparse
from functools import partial
import json
from pathlib import Path

from model_client import generate_json
from pipeline import analyze_document

if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('input',type=Path)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--doc-type',default='unknown',choices=['consent','privacy','terms','unknown'])
    parser.add_argument('--model',default='gemini-3.5-flash-lite')
    parser.add_argument('--timeout',type=float,default=120)
    parser.add_argument('--input-origin',choices=['text','pdf_extracted'],default='text')
    parser.add_argument('--variant',choices=['checklist','baseline','methodology'],default='methodology')
    parser.add_argument('--router-fallback',action='store_true',help='Разрешить штатную замену Gemini 3.8/3.6 на Router.')
    parser.add_argument('--fallback-models',nargs='*',default=None,help='Резервные модели при отказе основной.')
    parser.add_argument('--retries',type=int,default=2,help='Число автоматических повторов при временных сбоях API.')
    parser.add_argument('--skip-relations',action='store_true')
    args=parser.parse_args()
    if args.output.exists():
        parser.error('Выберите новое имя результата: файл уже существует.')
    if args.router_fallback and args.model not in ('gemini-3.8-flash','gemini-3.6-flash'):
        parser.error('Штатная замена Router доступна для gemini-3.8-flash и gemini-3.6-flash.')
    result=analyze_document(args.input.read_text(encoding='utf-8'),args.doc_type,provider='router',model=args.model,input_origin=args.input_origin,variant=args.variant,check_relations=not args.skip_relations,
                            client=partial(generate_json,timeout=args.timeout,router_fallback=args.router_fallback,retries=args.retries,fallback_models=args.fallback_models))
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'blocks':len(result['blocks']),'risks':len(result['risks']),'calls':len(result['calls']),'segmentation':result['segmentation_version']},ensure_ascii=False))
