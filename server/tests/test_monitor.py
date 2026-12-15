import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from monitor import classify,update_event


class DetectionTests(unittest.TestCase):
    costco={'id':'1','retailer':'Costco','url':'https://www.costco.com/p/-/1'}
    target={'id':'2','retailer':'Target','url':'https://www.target.com/p/-/A-2'}

    def test_queue_token_never_enters_observation(self):
        result=classify(self.costco,{'url':'https://wr.costco.com/?e=drop42&enqueuetoken=secret'})
        self.assertEqual(result,{'state':'open','event':'drop42'})

    def test_rate_limit_is_not_queue(self):
        self.assertEqual(classify(self.costco,{'http':429,'text':'waiting room'})['state'],'blocked')

    def test_costco_countdown_can_appear_on_product_host(self):
        text="You’re early! The queue for this product will begin soon. The event will begin at: 11:38 AM PST."
        self.assertEqual(classify(self.costco,{'text':text})['state'],'open')
        self.assertEqual(classify(self.costco,{'text':'You’re early! Browse this product.'})['state'],'unknown')

    def test_ended_queue_is_closed_even_on_queue_host(self):
        result=classify(self.costco,{'url':'https://wr.costco.com/?e=drop42','text':'The event has ended'})
        self.assertEqual(result['state'],'closed')

    def test_unknown_target_stock_does_not_close_drawing(self):
        self.assertEqual(classify(self.target,{'productValid':True,'text':'Out of Stock'})['state'],'unknown')

    def test_review_text_cannot_open_drawing(self):
        self.assertEqual(classify(self.target,{'productValid':True,'text':'Review: Enter drawing worked yesterday'})['state'],'unknown')

    def test_verified_purchase_control_opens_drawing(self):
        self.assertEqual(classify(self.target,{'productValid':True,'enterEnabled':True})['state'],'open')

    def test_marketplace_control_is_excluded(self):
        self.assertEqual(classify(self.target,{'productValid':True,'thirdParty':True,'enterEnabled':True})['state'],'excluded')

    def test_wrong_product_cannot_open_drawing(self):
        self.assertEqual(classify(self.target,{'productValid':False,'enterEnabled':True})['state'],'unknown')

    def test_repeated_open_and_unknown_do_not_resend(self):
        opened={'state':'open','event':'event1'}
        state,pending=update_event({},opened,self.target)
        self.assertTrue(pending)
        state['signalAccepted']=True
        state,_=update_event(state,{'state':'unknown'},self.target)
        state,pending=update_event(state,opened,self.target)
        self.assertFalse(pending)

    def test_failed_delivery_remains_pending(self):
        state,pending=update_event({}, {'state':'open','event':'a'},self.target)
        state['deliveryError']='timeout'
        state,pending=update_event(state,{'state':'open','event':'a'},self.target)
        self.assertTrue(pending)

    def test_known_current_event_is_suppressed(self):
        state,pending=update_event({}, {'state':'open','event':'a'},dict(self.target,knownEvent=True))
        self.assertFalse(pending)

    def test_new_event_after_confirmed_close_alerts(self):
        product=dict(self.target,knownEvent=True)
        state,_=update_event({}, {'state':'open','event':'a'},product)
        for _ in range(2):state,_=update_event(state,{'state':'closed'},product)
        state,pending=update_event(state,{'state':'open','event':'a'},product)
        self.assertTrue(pending)

    def test_known_baseline_can_clear_before_first_observed_open(self):
        product=dict(self.target,knownEvent=True)
        state={}
        for _ in range(2):state,_=update_event(state,{'state':'closed'},product)
        state,pending=update_event(state,{'state':'open','event':'a'},product)
        self.assertTrue(pending)

    def test_changed_queue_event_alerts(self):
        state,_=update_event({}, {'state':'open','event':'a'},self.costco)
        state['signalAccepted']=True
        state,pending=update_event(state,{'state':'open','event':'b'},self.costco)
        self.assertTrue(pending)


if __name__=='__main__':unittest.main()
