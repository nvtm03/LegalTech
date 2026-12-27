import json
import re
import unittest
import pipeline as PL
DC = {k: True for k in ('applies_to_block', 'explicit_adverse_trigger', 'not_mitigated_by_supplied_exception', 'context_sufficient', 'quote_includes_action_and_trigger')}

def fake(risks, rels):

    def c(p, s, **k):
        t = json.dumps(s)
        m = {'served_by': 'fake', 'latency_s': 0}
        if 'left_quote' in t:
            return ({'relations': [r for r in rels if r['left_quote'] in p and r['right_quote'] in p]}, m)
        ids = list(dict.fromkeys(re.findall('"id": "(b\\d+)"', p.split('<document_blocks>')[-1])))
        return ({'blocks': [dict(id=i, title='t', summary='s') for i in ids], 'open_questions': [], 'risks': [r for r in risks if r['block_id'] in ids]}, m)
    return c


Q1 = 'Исполнитель не несёт ответственности за любые убытки Заказчика ни при каких обстоятельствах.'
Q2 = 'Ограничение ответственности не применяется при умышленном нарушении обязательств Исполнителем.'
T = f'1. {Q1}\n\n2. {Q2}\n\n3. Стороны обмениваются документами по электронной почте в рабочие дни.'

def risk(q):
    return dict(block_id='b001', criterion_id='liability_intentional_excluded', category='liability', legal_source='ГК РФ, ст. 401', decision_checks=DC, quote=q, severity='high', reason='r', suggestion='s', related_block_ids=[])


def run(c):
    return PL.analyze_document(T, 'terms', client=c, variant='methodology', segmentation='paragraphs', check_relations=True, enable_llm_judge=False)

class RecheckContextTests(unittest.TestCase):

    def test_related_relation_is_cleared_after_exception_removed(self):
        c = fake([risk(Q1)], [dict(left_id='b001', right_id='b002', kind='exception', left_quote=Q1, right_quote=Q2, explanation='о')])
        r = run(c)
        self.assertTrue(r['risks'][0]['related_relation_ids'])
        (u, _, _) = PL.edit_block_and_recheck(r, T, 'b002', '2. Пункт исключён по соглашению сторон.', client=c)
        self.assertFalse(u['risks'][0].get('related_relation_ids'))
        self.assertNotEqual(u['risks'][0].get('context_status'), 'review_with_related_clause')

    def test_one_short_quote_does_not_fail_whole_analysis(self):
        self.assertEqual(run(fake([risk('не несёт')], []))['risks'], [])

    def test_valid_risk_survives_fragmentary_quote(self):
        result = run(fake([risk('не несёт'), risk(Q1)], []))
        self.assertEqual([r['quote'] for r in result['risks']], [Q1])
