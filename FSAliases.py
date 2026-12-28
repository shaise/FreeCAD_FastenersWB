# this file hold aliases of fastener types.
# so, in any case there are similar fastener types with just different name,
# or several differen types use the same icon, this table give a way to reuse the data

# to add a new aliass add it in the tables here, then:
# on FastenersCmd.py in FSScrewCommandTable table add an apropriate line.


# a table to reuse icons:
FSIconAliases = {
    'ASMEB18.2.2.4A' : 'ASMEB18.2.2.1A',
    'DIN1160-A': 'DIN1151-A',
    'DIN1160-B': 'DIN1151-A',
    'DIN84' : 'ISO1207',
    'DIN961' : 'ISO8676',
    'DIN933' : 'ISO4017',
    'DIN934' : 'ISO4032',
    'DIN7979': 'ISO8735',
    'GOST11860-1' : 'DIN1587',
    'GOST1144-1' : 'DIN96',
    'GOST1144-2' : 'DIN96',
    'GOST1144-3' : 'DIN7996',
    'GOST1144-4' : 'DIN7996',
    'ISO299' : 'DIN508',
    'ISO4015' : 'ISO4014',
    'ISO4016' : 'ISO4014',
    'ISO4018' : 'ISO4017',
    'ISO7380-1' : 'ISO7380',
    'ISO7049-C' : 'DIN7996',
    'ISO7049-R' : 'DIN7996',
    'ISO4161' : 'EN1661',
    'ISO4162' : 'EN1662',
    'ISO10663' : 'EN1661',
    'ISO7040' : 'DIN985',
    'ISO7041' : 'DIN985',
    'ISO8676' : 'ISO4017',
    'ISO8765' : 'ISO4014',
    'ISO7720' : 'ISO7719',
    'ISO10511' : 'DIN985',
    'ISO10512' : 'DIN985',
    'ISO10513' : 'ISO7719',
    'ISO12125' : 'ISO7043',
    'ISO12126' : 'ISO7044',
    'ISO15071' : 'EN1662',
    'ISO15072' : 'EN1662',
    'NFE25-514Z' : 'ISO7092',
    'NFE25-514M' : 'ISO7093-1',
    'NFE25-514L' : 'ISO7094',
    'DIN103Tap' : 'ScrewTap'
}

# a table to reuse similar type standards
FSTypeAliases = {
    'ISO299' : 'DIN508',
}

def FSGetIconAlias(name):
    if name in FSIconAliases:
        return FSIconAliases[name]
    return name

def FSGetTypeAlias(type):
    if type in FSTypeAliases:
        return FSTypeAliases[type]
    return type

def FSAppendAliasesToTable(table):
    for item in FSTypeAliases.keys():
        table[item] = table[FSTypeAliases[item]]
