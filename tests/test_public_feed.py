import base64
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import public_feed as feed

SESSION = '11111111-2222-3333-4444-555555555555'


def row(kind, **payload):
    return {'type': 'event_msg', 'timestamp': '2026-11-29T04:00:00Z',
            'payload': dict(type=kind, **payload)}


def completed(item_type, ident='item-1', **fields):
    return row('item_completed', thread_id=SESSION, item=dict(type=item_type, id=ident, **fields))


def encoded(value):
    return (json.dumps(value) + '\n').encode()


class PublicSummaryTests(unittest.TestCase):
    def test_private_channels_transcripts_and_raw_tool_envelopes_are_excluded(self):
        rows = [
            completed('Reasoning', raw_content='PRIVATE', summary_text=['PRIVATE']),
            completed('UserMessage', content=[dict(type='text', text='PRIVATE')]),
            completed('AgentMessage', phase='analysis', content=[dict(type='text', text='PRIVATE')]),
            {'type': 'response_item', 'payload': dict(type='message', phase='analysis',
                                                     role='assistant', content=[dict(text='DUPLICATE')])},
            {'type': 'realtime_item', 'payload': dict(type='frame', transcript='PRIVATE')},
            {'type': 'response_item', 'payload': dict(type='custom_tool_call_output', output='PRIVATE')},
            row('agent_reasoning', text='PRIVATE'),
        ]
        for value in rows:
            self.assertEqual(feed.summarize(value, SESSION), (None, None))

    def test_public_updates_are_sanitized_without_executing_or_echoing_technical_material(self):
        value=completed('AgentMessage', phase='commentary', content=[dict(type='text', text=
            'Checking \x1b[31mthe result\x1b[0m.\u202e\n'
            '```sh\ncat SECRET_RAW_OUTPUT\n``` '
            '`rm -rf /private` password=hunter-secret '
            'sk-proj-abcdefghijklmnopqrstuvwxyz https://example.test/?token=PRIVATE '
            '/home/private/secret.txt ' + 'x'*400)])
        event,state=feed.summarize(value,SESSION)
        text=event['text']
        self.assertIsNone(state);self.assertLessEqual(len(text),feed.MAX_TEXT)
        for secret in ('\x1b','\u202e','SECRET_RAW_OUTPUT','rm -rf','hunter-secret',
                       'sk-proj-', 'example.test','/home/private'):
            self.assertNotIn(secret,text)
        self.assertIn('Checking the result',text)

    def test_known_categories_preserve_only_allowed_metadata(self):
        cases=[
            (completed('CommandExecution',parsed_cmd=[dict(type='read',name='/private/config.py',cmd='SECRET')],
                       aggregated_output='SECRET',status='completed',exit_code=0),'reading','Read through files'),
            (completed('CommandExecution',parsed_cmd=[dict(type='search',query='SECRET',path='/private')]),
             'searching','Looked for matching information'),
            (completed('CommandExecution',parsed_cmd=[dict(type='list_files',path='/private')]),
             'reading','Looked through project files'),
            (completed('CommandExecution',parsed_cmd=[dict(type='unknown',cmd='pytest SECRET')]),
             'working','Ran a task'),
            (completed('FileChange',changes={'/private/a.py':dict(unified_diff='SECRET'),
                                            '/private/b.py':dict(unified_diff='SECRET')},status='completed'),
             'editing','Updated 2 files'),
            (completed('ImageView',path='/private/SECRET.png'),'viewing','Checked the appearance'),
            (completed('SubAgentActivity',kind='started',agent_path='/private/SECRET'),
             'delegating','Asked a helper to take a look'),
        ]
        for value,category,text in cases:
            event,state=feed.summarize(value,SESSION)
            self.assertEqual(event['category'],category);self.assertEqual(event['text'],text)
            self.assertIsNone(state)
            self.assertNotIn('SECRET',json.dumps(event));self.assertNotIn('/private',json.dumps(event))
        self.assertEqual(feed.summarize(cases[0][0],SESSION)[0]['files'],['config.py'])

    def test_command_failure_is_an_event_not_a_false_owner_completion(self):
        value=completed('CommandExecution',parsed_cmd=[],status='failed',exit_code=1)
        event,state=feed.summarize(value,SESSION)
        self.assertEqual(event['category'],'attention');self.assertIsNone(state)
        self.assertEqual(feed.summarize(row('task_complete',error={'message':'SECRET'}),SESSION)[1],'attention')
        self.assertEqual(feed.summarize(row('task_complete'),SESSION)[1],'complete')
        self.assertEqual(feed.summarize(row('task_started'),SESSION)[1],'working')

    def test_public_message_phase_remains_available_for_final_only_speech(self):
        for phase in ('commentary','final_answer'):
            value=completed('AgentMessage',phase=phase,content=[dict(type='text',text='The check is finished.')])
            self.assertEqual(feed.summarize(value,SESSION)[0]['phase'],phase)
        self.assertIsNone(feed.summarize(completed('AgentMessage',content=[dict(type='text',text='Hidden')]),SESSION)[0])

    def test_canonical_message_requires_assistant_public_phase_and_finished_content(self):
        for role,phase,status in [('user','final_answer','completed'),('assistant','analysis','completed'),
                                   ('assistant',None,'completed'),('assistant','final_answer','in_progress')]:
            r=dict(type='response_item',payload=dict(type='message',role=role,phase=phase,status=status,
                                                    content=[dict(type='output_text',text='Excluded')]))
            self.assertIsNone(feed.summarize(r,SESSION)[0])


class FeedCursorTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.home=Path(self.temp.name);self.path=self.home/'events.jsonl';self.path.write_bytes(b'')
        db=sqlite3.connect(self.home/'state_test.sqlite')
        db.execute('create table threads(id text, rollout_path text)')
        db.execute('insert into threads values(?,?)',(SESSION,str(self.path)));db.commit();db.close()

    def read(self,cursor=None,limit=12):
        return feed.read_feed(SESSION,cursor,limit,self.home)

    def append(self,*values):
        with self.path.open('ab') as f:
            for value in values:f.write(encoded(value))

    def test_incremental_reads_keep_state_deduplicate_and_never_repeat_history(self):
        a=completed('ImageView',ident='image1',path='SECRET')
        self.append(row('task_started'),a,a)
        first=self.read();self.assertEqual(first['state'],'working');self.assertEqual(len(first['events']),2)
        second=self.read(first['next_cursor']);self.assertEqual(second['events'],[])
        self.append(a,completed('FileChange',ident='edit1',changes={'a.py':{}}),row('task_complete'))
        last=self.read(second['next_cursor'])
        self.assertEqual(last['state'],'complete');self.assertEqual(len(last['events']),2)
        self.assertFalse(last['reset'])

    def test_partial_json_line_is_not_lost_or_narrated_early(self):
        self.append(row('task_started'));start=self.read()
        line=encoded(completed('ImageView',ident='image1'));cut=len(line)//2
        with self.path.open('ab') as f:f.write(line[:cut])
        partial=self.read(start['next_cursor']);self.assertEqual(partial['events'],[])
        with self.path.open('ab') as f:f.write(line[cut:])
        final=self.read(partial['next_cursor'])
        self.assertEqual([e['category'] for e in final['events']],['viewing'])

    def test_helper_completion_with_same_item_id_is_not_suppressed(self):
        self.append(completed('SubAgentActivity',ident='helper1',kind='started'))
        first=self.read()
        self.append(completed('SubAgentActivity',ident='helper1',kind='completed'))
        last=self.read(first['next_cursor'])
        self.assertEqual([e['text'] for e in last['events']],['A helper finished its check'])
        self.assertEqual(last['state'],'unknown')

    def test_capital_text_wrapper_and_canonical_message_deduplicate_across_polls(self):
        wrapped=completed('AgentMessage',ident='msg_example',phase='final_answer',
                          content=[dict(type='Text',text='The comparison is ready.')])
        canonical=dict(type='response_item',timestamp='2026-11-29T04:00:00Z',payload=dict(
            type='message',id='msg_example',role='assistant',phase='final_answer',status='completed',
            content=[dict(type='output_text',text='The comparison is ready.')]))
        self.append(wrapped)
        first=self.read();self.assertEqual(first['events'][0]['text'],'The comparison is ready.')
        self.append(canonical)
        second=self.read(first['next_cursor']);self.assertEqual(second['events'],[])
        canonical['payload']['id']='msg_fallback'
        self.append(canonical)
        fallback=self.read(second['next_cursor'])
        self.assertEqual(len(fallback['events']),1);self.assertEqual(fallback['events'][0]['phase'],'final_answer')

    def test_truncation_and_same_inode_rewrite_reset_the_cursor(self):
        self.append(row('task_started'));first=self.read()
        self.path.write_bytes(encoded(row('task_complete')))
        result=self.read(first['next_cursor']);self.assertTrue(result['reset']);self.assertEqual(result['state'],'complete')
        self.path.write_bytes(encoded(row('task_started'))+encoded(completed('ImageView',ident='new')))
        changed=self.read(result['next_cursor']);self.assertTrue(changed['reset']);self.assertEqual(changed['state'],'working')

    def test_limit_keeps_latest_events_in_chronological_order(self):
        self.append(*(completed('ImageView',ident=str(i)) for i in range(8)))
        result=self.read(limit=3)
        self.assertEqual([e['id'] for e in result['events']],['item:5','item:6','item:7'])
        self.assertEqual(result['omitted'],5)
        self.assertEqual(self.read(result['next_cursor'])['events'],[])

    def test_oversized_record_does_not_stall_incremental_feed(self):
        with patch.object(feed,'MAX_READ',300):
            first=self.read()
            self.path.write_bytes(encoded({'type':'response_item','payload':{'type':'reasoning','text':'PRIVATE'*200}})+
                                  encoded(completed('ImageView',ident='after-huge')))
            result=first;events=[]
            for _ in range(10):
                result=self.read(result['next_cursor']);events.extend(result['events'])
                if not result['has_more']:break
            self.assertEqual([e['id'] for e in events],['item:after-huge'])
            self.assertFalse(result['has_more'])

    def test_cursor_cannot_switch_sessions_or_supply_a_path(self):
        result=self.read();data=json.loads(base64.urlsafe_b64decode(result['next_cursor']))
        data['session']='aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee'
        forged=base64.urlsafe_b64encode(json.dumps(data).encode()).decode()
        with self.assertRaises(ValueError):self.read(forged)
        with self.assertRaises(ValueError):self.read('/etc/passwd')


if __name__=='__main__':unittest.main()
