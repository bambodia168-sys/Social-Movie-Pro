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
