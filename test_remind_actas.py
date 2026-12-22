from flask import Flask
import tempfile
import unittest
from unittest.mock import patch
from db import init_db, get_db
from remind_actas import remind


class ReminderTest(unittest.TestCase):
    def setUp(self):
        app = Flask(__name__)
        app.config['DATABASE'] = self.enterContext(tempfile.TemporaryDirectory())+'/demo.db'
        self.enterContext(app.app_context())
        init_db()
        self.send = self.enterContext(patch('remind_actas.send_email', return_value=True))
        self.users = [s+'@edumelilla.es' for s in 'abc']
        with get_db() as db:
            db.execute("INSERT INTO audit_logs(actor_type,action,target_id) VALUES('system','actas_enviadas','batch')")
            for i,(who,status,batch) in enumerate([(0,'PENDING','batch'),(0,'SIGNED','batch'),
                    (0,'PENDING','batch'),(1,'PENDING','batch'),(2,'SIGNED','batch'),(2,'PENDING','other')]):
                db.execute("INSERT INTO documents(id,filename) VALUES(?,'a.pdf')",(str(i),))
                db.execute('INSERT INTO actas_sent VALUES(?,?,?,?)',(str(i),str(i),batch,'Grupo'+str(i)))
                db.execute("INSERT INTO signatures(id,document_id,user_name,user_email,status) VALUES(?,?,'test',?,?)",
                           (str(i),str(i),self.users[who],status))

    def test_only_remaining_and_no_repeat(self):
        def finish(*args, **kwargs):
            with get_db() as db:
                db.execute("UPDATE signatures SET status='SIGNED' WHERE user_email=?", (self.users[1],))
            return True
        self.send.side_effect = finish
        self.assertEqual(remind('batch',self.users),(1,0))
        self.assertEqual(remind('batch',self.users),(0,0))
        self.send.assert_called_once()
        email, subject, text, html = self.send.call_args.args
        self.assertEqual(email,self.users[0])
        self.assertIn('Recordatorio · 2 actas', subject)
        for part in [text,html]:
            self.assertIn('Grupo0',part)
            self.assertIn('Grupo2',part)
            self.assertNotIn('Grupo1',part)

    def test_no_pending(self):
        with get_db() as db:
            db.execute("UPDATE signatures SET status='SIGNED'")
        self.assertEqual(remind('batch',self.users),(0,0))
        self.send.assert_not_called()

    def test_unknown_batch(self):
        with self.assertRaises(ValueError):
            remind('missing',self.users)
        self.send.assert_not_called()

    def test_annexes_combined_and_alone(self):
        with get_db() as db:
            for i,who in enumerate([0,0,2,1],10):
                db.execute("INSERT INTO documents(id,filename) VALUES(?,'privado.pdf')",(str(i),))
                db.execute("INSERT INTO signatures(id,document_id,user_name,user_email,status) VALUES(?,?,'test',?,?)",
                           (str(i),str(i),self.users[who],'SIGNED' if i==13 else 'PENDING'))
        ids = ('10','11','12','13','10','0')
        self.assertEqual(remind('batch',self.users,ids),(3,0))
        self.assertEqual(remind('batch',self.users,ids),(0,0))
        self.assertEqual([c.args[0] for c in self.send.call_args_list],self.users)
        for call,title in zip(self.send.call_args_list,['2 actas y 2 anexos','1 acta pendiente','1 anexo pendiente']):
            for part in call.args[1:]:
                self.assertIn(title,part)
                self.assertNotIn('privado.pdf',part)
            for part in call.args[2:]:
                self.assertEqual('en papel' in part,call.args[0]!=self.users[2])
                self.assertEqual('anexo' in part,call.args[0]!=self.users[1])
