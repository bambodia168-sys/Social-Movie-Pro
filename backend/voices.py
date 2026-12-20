"""Editable character presets based on two Khmer voices."""
def preset(number, label, khmer, gender, pitch, rate):
    return dict(id=number, label=label, khmer=khmer,
                voice='km-KH-' + ('PisethNeural' if gender=='m' else 'SreymomNeural'),
                pitch=f'{pitch:+d}Hz', rate=f'{rate:+d}%')

VOICES = {
    'supporting_male': preset('01','Supporting male','តួរងប្រុស','m',6,5),
    'female': preset('02','Lead female','តួឯកស្រី','f',2,0),
    'male': preset('03','Lead male','តួឯកប្រុស','m',-4,0),
    'supporting_female': preset('04','Supporting female','តួរងស្រី','f',5,3),
    'father': preset('05','Father','ឪពុក','m',-10,-8),
    'mother': preset('06','Mother','ម្តាយ','f',-5,-5),
    'grandfather': preset('07','Grandfather','ជីតា','m',-18,-15),
    'grandmother': preset('08','Grandmother','ជីដូន','f',-12,-12),
    'boy': preset('09','Young boy','ក្មេងប្រុស','m',20,10),
    'girl': preset('10','Young girl','ក្មេងស្រី','f',20,10),
    'villain_male': preset('11','Male villain','តួអាក្រក់ប្រុស','m',-12,-5),
    'villain_female': preset('12','Female villain','តួអាក្រក់ស្រី','f',-8,-3),
    'extra_male': preset('13','Extra male','តួសាមញ្ញប្រុស','m',8,8),
    'extra_female': preset('14','Extra female','តួសាមញ្ញស្រី','f',12,8),
    'narrator_male': preset('15','Male narrator','អ្នកនិទានប្រុស','m',-5,-5),
    'narrator_female': preset('16','Female narrator','អ្នកនិទានស្រី','f',0,-5),
}

# Additional casting styles. Edge uses the same two base voices with prosody
# variations; the optional neural engine receives the descriptive role prompt.
VOICES.update({
    'old_man': preset('17','Old man','បុរសចំណាស់','m',-22,-18),
    'old_lady': preset('18','Old lady','ស្ត្រីចំណាស់','f',-17,-16),
    'teen_male': preset('19','Teen male','យុវជន','m',14,8),
    'teen_female': preset('20','Teen female','យុវតី','f',12,7),
    'young_adult_male': preset('21','Young adult male','បុរសវ័យក្មេង','m',9,4),
    'young_adult_female': preset('22','Young adult female','ស្ត្រីវ័យក្មេង','f',8,4),
    'mature_male': preset('23','Mature male','បុរសវ័យកណ្តាល','m',-15,-7),
    'mature_female': preset('24','Mature female','ស្ត្រីវ័យកណ្តាល','f',-9,-7),
    'crowd': preset('25','Crowd / group representative','សំឡេងហ្វូងមនុស្ស','m',3,6),
    'announcer_male': preset('26','Male announcer','អ្នកប្រកាសប្រុស','m',-3,-2),
    'announcer_female': preset('27','Female announcer','អ្នកប្រកាសស្រី','f',1,-2),
    'neutral': preset('28','Neutral / uncertain','សំឡេងធម្មតា','f',0,0),
})

# Family roles are explicit cast choices, never inferred from pitch alone.
VOICES.update({
    'daughter': preset('29','Daughter','កូនស្រី','f',8,3),
    'son': preset('30','Son','កូនប្រុស','m',6,3),
    'sister': preset('31','Sister','បងស្រី / ប្អូនស្រី','f',3,0),
    'brother': preset('32','Brother','បងប្រុស / ប្អូនប្រុស','m',0,0),
})
