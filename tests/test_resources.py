"""Attribution, metric denominators, and identity changes must remain explicit."""
from __future__ import annotations
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import resources as r
from runtime import ResourceError

STAMP='2026-01-01T00:00:00+00:00'
def proc(pid,ppid,cpu=1.0,rss=100):
    return {'pid':pid,'ppid':ppid,'started_at':STAMP,'command':'fixture process','cpu_percent':cpu,'rss_kib':rss}
def root(identity,pid):return {'id':identity,'pid':pid,'label':identity,'appearances':[identity]}
def snap(*rows):return {'processes':{row['pid']:row for row in rows}}


class ResourceContracts(unittest.TestCase):
    def test_nearest_roots_and_missing_parents_do_not_double_count(self):
        roots=[root('%1',10),root('%2',12)]
        snapshot=snap(proc(10,1),proc(11,10),proc(12,11),proc(13,12),proc(14,999))
        rows,unassigned=r.attribute(roots,snapshot,snapshot['processes'],roots)
        self.assertEqual([{10,11},{12,13}],[{p['pid'] for p in row['processes']} for row in rows])
        self.assertEqual(1,unassigned)
        self.assertEqual([200,200],[row['rss_kib_sum'] for row in rows])

    def test_root_reuse_respawn_and_unavailable_roots_remain_unknown(self):
        roots=[root('%1',10)];snapshot=snap(proc(10,1),proc(11,10))
        changed=dict(proc(10,1),started_at='2026-01-02T00:00:00+00:00')
        for verification,current,status in [({10:changed},roots,'root_changed'),
                                            ({10:proc(10,1)},[root('%1',20)],'pane_changed'),
                                            ({},roots,'root_unavailable'),
                                            ({10:proc(10,1)},[dict(root('%1',10),changed=True)],'pane_changed')]:
            with self.subTest(status=status):
                rows,_=r.attribute(roots,snapshot,verification,current)
                self.assertEqual(status,rows[0]['attribution']);self.assertIsNone(rows[0]['cpu_percent_sum'])
                self.assertEqual([],rows[0]['processes'])

    def test_duplicate_pane_roots_are_ambiguous_and_unknown_metrics_are_not_zero(self):
        roots=[root('%1',10),root('%2',10)];snapshot=snap(proc(10,1))
        rows,_=r.attribute(roots,snapshot,snapshot['processes'],roots)
        self.assertTrue(all(row['attribution']=='duplicate_root' for row in rows))
        self.assertTrue(all(row['rss_kib_sum'] is None for row in rows))
        roots=[root('%1',10)];snapshot=snap(proc(10,1,cpu=None),proc(11,10))
        row=r.attribute(roots,snapshot,snapshot['processes'],roots)[0][0]
        self.assertIsNone(row['cpu_percent_sum']);self.assertEqual(1,row['cpu_known_count'])
        self.assertEqual(200,row['rss_kib_sum']);self.assertEqual(2,row['process_count'])

    def test_cycles_are_rejected_without_recursion(self):
        for rows in [(proc(10,10),),(proc(10,11),proc(11,10))]:
            with self.subTest(rows=rows),self.assertRaisesRegex(ResourceError,'cycle'):r.validate_graph(snap(*rows)['processes'])

    def test_ps_columns_match_both_platforms_and_preserve_name_spaces(self):
        data=b' 10 1 12.3 8192 Tue Nov 17 12:34:56 2026 /path with spaces/python\n 11 10 - - Tue Nov 17 12:34:57 2026 worker\nmalformed row\n'
        rows,skipped=r.parse_ps(data)
        self.assertEqual('/path with spaces/python',rows[10]['command'])
        self.assertEqual('2026-11-17T12:34:56+00:00',rows[10]['started_at'])
        self.assertIsNone(rows[11]['cpu_percent']);self.assertEqual(1,skipped)
        self.assertEqual(8192,rows[10]['rss_kib'])

    def test_provider_requires_local_identity_and_explicit_metric_basis(self):
        packet={'schema':r.PROCESS_SCHEMA,'pid_scope':'local','observed_at':STAMP,'coverage':'fixture only',
                'cpu_basis':'fixture averages','processes':[proc(10,1)]}
        self.assertEqual('fixture averages',r.parse_packet(packet)['cpu_basis'])
        for change in ({'pid_scope':'container-other'},{'cpu_basis':None},{'observed_at':'yesterday'},
                       {'processes':[proc(10,1),proc(10,1)]},{'processes':[proc(10,1,cpu=float('nan'))]}):
            with self.subTest(change=change),self.assertRaises(ResourceError):r.parse_packet(dict(packet,**change))

    def test_large_cpu_values_are_not_capped_at_one_core_and_bad_types_fail(self):
        self.assertEqual(250.5,r.process_row(proc(10,1,cpu=250.5))['cpu_percent'])
        for raw in (proc(10,1,cpu=True),proc(10,1,rss=-1),proc(10,1,cpu=float('inf')),proc(10,1,cpu=10**400)):
            with self.assertRaises(ResourceError):r.process_row(raw)

    def test_sort_puts_unknown_last_and_tree_does_not_offer_process_control(self):
        rows=[dict(root('%1',1),cpu_percent_sum=None),dict(root('%2',2),cpu_percent_sum=4)]
        self.assertEqual('%2',r.ordered({'roots':rows},'cpu')[0]['id'])
        self.assertIsNone(r.total([], 'rss_kib'))


if __name__=='__main__':unittest.main()
