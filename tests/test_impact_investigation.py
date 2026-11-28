import csv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from y9c_review import impact_investigation as engine

class ImpactInvestigationTests(unittest.TestCase):
    def requirement(self,document):
        return {'document':document,'version':'2025-04-01' if document=='old' else '2026-09-30','explicit_margin':document!='old','page':1,'clause':'exclusion','context':'Exclude'}
    def run_investigation(self):return engine.investigate('new','old')
    def test_reporting_reclassification_conserves_portfolio_and_destination(self):
        with tempfile.TemporaryDirectory() as temp,patch.object(engine,'FOLDER',Path(temp)),patch.object(engine,'requirement',side_effect=self.requirement):
            result=self.run_investigation();totals=result['totals']
            self.assertEqual(totals['reporting_difference'],-40000)
            self.assertEqual(totals['rwa_attribution_difference'],-40000)
            self.assertEqual(totals['portfolio_rwa'],320000)
            self.assertEqual(totals['revised_securities']-totals['existing_securities'],40000)
            self.assertTrue(all(c['pass'] for c in result['checks']))
            self.assertEqual([r['loan_id'] for r in result['affected_records']],['LN-2001','LN-2002'])
    def test_source_edit_recalculates_instead_of_replaying_fixed_numbers(self):
        with tempfile.TemporaryDirectory() as temp,patch.object(engine,'FOLDER',Path(temp)),patch.object(engine,'requirement',side_effect=self.requirement):
            original=self.run_investigation();path=Path(temp)/'loan_positions.csv'
            with path.open() as stream:rows=list(csv.DictReader(stream))
            next(r for r in rows if r['loan_id']=='LN-2002')['margin_indicator']='0'
            with path.open('w',newline='') as stream:
                writer=csv.DictWriter(stream,fieldnames=engine.FIELDS);writer.writeheader();writer.writerows(rows)
            revised=self.run_investigation()
            self.assertEqual(revised['totals']['reporting_difference'],-25000)
            self.assertNotEqual(original['run_id'],revised['run_id'])
    def test_no_new_exclusion_does_not_manufacture_a_version_impact(self):
        def requirement(doc):return {**self.requirement(doc),'explicit_margin':True}
        with tempfile.TemporaryDirectory() as temp,patch.object(engine,'FOLDER',Path(temp)),patch.object(engine,'requirement',side_effect=requirement):
            result=self.run_investigation()
            self.assertFalse(result['requirement']['change_detected'])
            self.assertEqual(result['totals']['reporting_difference'],0)
    def test_missing_capital_record_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp,patch.object(engine,'FOLDER',Path(temp)),patch.object(engine,'requirement',side_effect=self.requirement):
            _,_,path=engine.initialize();lines=path.read_text().splitlines();path.write_text('\n'.join(lines[:-1])+'\n')
            with self.assertRaisesRegex(ValueError,'exactly one'):self.run_investigation()

    def test_nonpurpose_margin_facility_is_not_automatically_reclassified(self):
        with tempfile.TemporaryDirectory() as temp,patch.object(engine,'FOLDER',Path(temp)),patch.object(engine,'requirement',side_effect=self.requirement):
            _,path,_=engine.initialize()
            with path.open() as stream:rows=list(csv.DictReader(stream))
            next(r for r in rows if r['loan_id']=='LN-2002')['use_of_proceeds_code']='OPERATING'
            with path.open('w',newline='') as stream:
                writer=csv.DictWriter(stream,fieldnames=engine.FIELDS);writer.writeheader();writer.writerows(rows)
            result=self.run_investigation()
            self.assertEqual(result['totals']['reporting_difference'],-25000)
            row=next(r for r in result['records'] if r['loan_id']=='LN-2002')
            self.assertEqual(row['margin_indicator'],1)
            self.assertEqual(row['margin_loan'],0)

    def test_missing_classification_requires_review_before_calculation(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(engine, 'FOLDER', Path(temp)), patch.object(engine, 'requirement', side_effect=self.requirement):
            _, path, _ = engine.initialize()
            with path.open(newline='') as stream:
                rows = list(csv.DictReader(stream))
            rows[2]['use_of_proceeds_code'] = ''
            with path.open('w', newline='') as stream:
                writer = csv.DictWriter(stream, fieldnames=engine.FIELDS)
                writer.writeheader()
                writer.writerows(rows)
            with self.assertRaisesRegex(ValueError, 'requires use_of_proceeds_code'):
                self.run_investigation()
