"""The words by which a note may be about your own money, for `private.why_private`.

These lists only have to be wide. A word too many costs you one click, a word too few a leak.
"""

from __future__ import annotations

import re
import unicodedata


def even(text: str) -> str:
    """One spelling for each word: ख़रीदा and खरीदा, and no invisible letters."""
    text = unicodedata.normalize("NFC", text).replace("\u093c", "")
    return re.sub("[\u200b-\u200d\ufeff]", "", text).lower()


def words(text: str) -> frozenset[str]:
    return frozenset(even(text).split())


# You and your family.
_YOURS = words(
    "my mine our ours mera mere meri hamara hamare hamari humara humare humari maine humne hamne "
    "मेरा मेरे मेरी हमारा हमारे हमारी मैंने मैने हमने"
)
_FAMILY = words(
    "wife husband spouse father mother dad daddy mom mum mama papa mummy parents son daughter "
    "brother sister uncle aunt cousin nephew niece grandfather grandmother grandpa grandma "
    "family child children kid kids fiance fiancee girlfriend boyfriend friend friends bro "
    "bhaiya bhabhi patni biwi bivi pati pita pitaji maa mata bete beti bachche bacche bacchon "
    "bhai behen bahan didi dada dadi nana nani chacha chachi mami tau mausi bua sasur saas jija "
    "saala saali damad bahu parivar gharwale gharwali dost yaar पत्नी बीवी पति पिता पिताजी पापा "
    "माँ मां मम्मी माता बेटा बेटे बेटी बेटियों बच्चा बच्चे बच्चों भाई भैया भाभी बहन दीदी दादा "
    "दादी नाना नानी चाचा चाची मामा मामी ताऊ मौसी बुआ ससुर सास जीजा दामाद बहू परिवार घरवाले "
    "घरवालों दोस्त यार"
)
WITH_SHARES = _YOURS | _FAMILY
PERSON = WITH_SHARES | words(
    "i me myself we us ourselves mai mujhe mujhko mujhse hum hume hamein humein hamko humko hamse "
    "humse apna apne apni khud hoon hun मैं मुझे मुझको मुझसे मुझ हम हमें हमको हमसे अपना अपने अपनी "
    "खुद हूँ हूं"
)
# English or Greek words too. They count only among other Hindi words.
PERSON_IN_HINDI = words("main beta mein")
HINDI = words(
    "hai hain hoon hun tha thi ka ki ke ko se ne nahi nahin kar karta karti karna raha rahi rahe "
    "liya liye diya diye aur par pe bhi mera mere meri"
)
WILL = re.compile(r"(?:\w{2,}(?:unga|ungi|oonga|oongi)|\S+(?:ूंगा|ूंगी|ूँगा|ूँगी|ऊंगा|ऊंगी|ऊँगा|ऊँगी))$")

MONEY = words(
    "money cash rupee rupees rs inr usd dollar dollars euro euros paisa paise paisey paison "
    "rupaye rupaya rupay rupiya rupaiya raqam rakam dhan daulat wealth networth savings saving "
    "bachat capital tax taxes itr refund debt debts loan loans emi emis mortgage borrowing "
    "borrowings udhaar udhar udhari karz karza karj qarz rent kiraya income salary salaries wage "
    "wages bonus gratuity pension premium insurance bima inheritance dowry alimony fee fees bill "
    "bills kharch kharcha kharche expense expenses budget profit profits loss losses munafa "
    "nuksan nuksaan ghata fayda faida tankhwah tankha vetan kamai gold silver sona sone chandi "
    "zevar jewellery jewelry gehne crypto bitcoin house flat apartment land plot property zameen "
    "jameen makan makaan ghar jaydad jaidad पैसा पैसे पैसों रुपया रुपये रुपए रुपयों रकम धन दौलत "
    "नकद नकदी संपत्ति बचत पूंजी पूँजी टैक्स कर्ज कर्जा ऋण उधार उधारी लोन किस्त किस्तें ईएमआई "
    "किराया आय आमदनी कमाई वेतन तनख्वाह सैलरी बोनस पेंशन प्रीमियम बीमा विरासत दहेज फीस बिल खर्च "
    "खर्चा खर्चे बजट मुनाफा नुकसान घाटा फायदा सोना सोने चांदी चाँदी जेवर गहने क्रिप्टो बिटकॉइन "
    "घर मकान फ्लैट जमीन प्लॉट जायदाद"
)
BANK = words(
    "bank banks account accounts khata khate khaate khaata demat fd fds rd ppf epf pf nps gpf "
    "ssy sukanya deposit deposits locker upi card cards atm cheque cheques broker balance wallet "
    "zerodha upstox groww angel fyers paytm phonepe gpay passbook बैंक बैंकों खाता खाते खातों "
    "अकाउंट डीमैट एफडी आरडी पीपीएफ ईपीएफ पीएफ एनपीएस जमा लॉकर कार्ड चेक यूपीआई पासबुक"
)
DEALT = words(
    "bought sold own owns owned hold holds holding holdings held invested purchased pledged "
    "exited lost borrow borrowed lend lent loaned owe owes owed owing repay repaid earn earns "
    "earned deposited withdrew withdrawn inherited pay pays paid spend spent save saved kharida "
    "kharide kharidi khareeda khareede khareedi becha beche bechi bech nivesh lagaya lagaye "
    "lagayi lagai girvi bachata bachati bachaya bachaye bachta kamaya kamaye kamata kamati "
    "chukaya chukana lautana lautaya खरीदा खरीदे खरीदी बेचा बेचे बेची बेच निवेश लगाया लगाए लगाये "
    "लगाई लगायी गिरवी बचाता बचाती बचाया बचाए बचता कमाया कमाए कमाता कमाती चुकाया चुकाना लौटाना "
    "लौटाया"
)
"""What you have done or have. "Buy" and "sell" alone are how rules are written."""
HAVE = words("paas pass have has had got पास")
"""Alone only "paas" says that you own something. The English ones need a share or a company."""
PAAS = words("paas पास")
POSITION = words("position positions stake portfolio portfolios watchlist पोर्टफोलियो होल्डिंग")
HOUSEHOLD = (
    words(
        "emi emis kist kiste kisht kishte ornaments jewellery jewelry zevar gehne girvi udhaar "
        "udhar udhari kharcha kharche salary salaries lpa payslip raise savings bachat alimony "
        "dowry divorce wedding shaadi shadi marriage retire retiring retirement naukri job "
        "jobless unemployed quit resigned dukaan dukan flats makan makaan kiraya rent rented "
        "landlord tenant tuition ppf epf gpf nps ssy sukanya demat folio passbook locker taxman "
        "broke bankrupt runway lautaye lautaya lautana lautane lottery vasiyat inheritance "
        "grandpa grandma punji poonji pocket package किस्त किस्तें ईएमआई जेवर गहने गिरवी उधार "
        "उधारी खर्चा खर्चे खर्च तनख्वाह सैलरी वेतन बचत शादी तलाक नौकरी रिटायर दुकान मकान किराया "
        "ट्यूशन पीपीएफ ईपीएफ एनपीएस डीमैट लॉकर पासबुक लौटाए लौटाये लौटाया लौटाना लौटाने वसीयत "
        "विरासत पूंजी पूँजी"
    )
    | _FAMILY
)
"""The money of a home. Rules for trading and news about companies hardly ever use these words, so
one of them is enough, whoever it is about."""
OWING = words(
    "owe owes owed owing lent loaned borrowed repaid ornaments mortgage mortgaged "
    "उतर utar chukaya chukana चुकाया चुकाना"
)
OWED_BACK = re.compile(
    r"(?<!\S)(?:(?:paid|pay|pays|paying) (?:back|off|up)|(?:under|on|personal|home|car|gold) loans?"
    r"|(?:an?|one|the|ek|एक) (?:\S+ )?(?:loan|लोन)|(?:loan|लोन) (?:chal|baaki|baki|चल|बाकी)\S*)"
    r"(?!\S)"
)
AT_STAKE = words(
    "sitting stuck trapped bet betting too much most heavy overweight underwater averaged "
    "average avg entry added phansa phasa phansi fansa fasa atka bahut zyada फंसा फँसा फंसी फंसे "
    "अटका बहुत ज्यादा down up red green"
)
"""How one speaks of a holding without saying that it is one."""
GONE = words(
    "went goes going into in laga lagi lage lagaya chala chali chale gaya gayi gaye jayega jayegi "
    "लगा लगी लगे चला चली चले गया गई गयी गए जाएगा जाएगी"
)
WHOLE = words(
    "all everything entire whole sab saara sara saare saari sari poora pura poore pure poori puri "
    "sabkuch most सब सारा सारे सारी पूरा पूरे पूरी सबकुछ"
)
HALF = words("half aadha aadhe aadhi adha adhe adhi आधा आधे आधी")
MOVED = words(
    "gave give gives given got get gets took take received receive send sent transferred "
    "returned return cost costs put diya diye di dena dene liya liye li lena lene mila mile "
    "daala daale dala rakha rakhe रखा रखे दिया दिए दिये दी देना देने लिया लिए लिये ली लेना लेने "
    "मिला मिले डाला डाले वापस"
)

# With a figure before them these are always a sum of money, or as good as one.
UNITS = even(
    "k l lac lacs lakh lakhs cr crs crore crores mn mio million millions bn billion billions "
    "thousand hazaar hazar hajaar hajar karod caror peti khokha khoka grand हजार लाख करोड अरब "
    "पेटी खोखा"
).split()
CURRENCY = even(
    "₹ $ € £ rs inr usd eur gbp re rupee rupees dollar dollars euro euros rupaye rupaya rupay "
    "rupiya rupaiya paise paisa bucks रुपये रुपए रुपया रुपयों"
).split()
PARTS = even("sava dedh dhai adhai paune saadhe sadhe सवा डेढ ढाई अढाई पौने साढे").split()
"""A quarter more, one and a half, two and a half: only ever said of an amount."""

COMPANIES = even(
    "reliance|tcs|hdfc|icici|infosys|infy|itc|sbi|airtel|bharti|kotak|axis bank|bajaj|hul|"
    "hindustan unilever|larsen|l&t|maruti|asian paints|titan|sun pharma|wipro|hcl|ongc|ntpc|"
    "power grid|tata|adani|jsw|ultratech|nestle|britannia|cipla|dr reddy|divis|eicher|hero moto|"
    "mahindra|indusind|coal india|grasim|hindalco|vedanta|bpcl|ioc|zomato|eternal|swiggy|paytm|"
    "nykaa|dmart|irctc|irfc|hal|bel|bhel|suzlon|yes bank|idea|vodafone|lic|jio|pnb|canara|idfc|"
    "bandhan|trent|varun|polycab|dixon|pidilite|havells|nifty bees|niftybees|parag parikh|ppfas|"
    "mirae|quant fund|apple|tesla|nvidia|google|microsoft|amazon|रिलायंस|टीसीएस|एचडीएफसी|"
    "आईसीआईसीआई|इन्फोसिस|इंफोसिस|आईटीसी|एसबीआई|एयरटेल|कोटक|बजाज|मारुति|टाइटन|विप्रो|टाटा|अडानी|"
    "अदानी|जोमैटो|पेटीएम|एलआईसी|महिंद्रा|वेदांता|कोल इंडिया|सुजलॉन"
).split("|")
"""Widely held ones, for texts without capital letters. Your own names come on top."""

# Capitalised in the middle of a sentence without being the name of a company or a person.
PLAIN_CAPITALS = words(
    "monday tuesday wednesday thursday friday saturday sunday january february march april may "
    "june july august september october november december india indian nifty sensex diwali holi "
    "english hindi european american asian chinese japanese budget excel obsidian finbuzz google"
)
# Said in rules and about companies. They are taken out before anything else is looked at.
NOTHING_MEANT = re.compile(
    r"(?<!\S)(?:stop ?loss(?:es)?|position siz(?:e|es|ing)|(?:my|our|your|his|her|its|their) own"
    r"|(?:not )?at all|after all|above all|first of all|cash flows?|bank nifty|i e)(?!\S)"
)
