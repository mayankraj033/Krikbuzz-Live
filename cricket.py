"""One event is one delivery, including wides. Over numbers start at one."""
import random
from time import time

TEAMS = {
    'IND': ['Rohit Sharma', 'Shubman Gill', 'Virat Kohli', 'Suryakumar Yadav',
            'Rishabh Pant', 'Hardik Pandya', 'Ravindra Jadeja', 'Axar Patel',
            'Kuldeep Yadav', 'Jasprit Bumrah', 'Arshdeep Singh'],
    'AUS': ['Travis Head', 'Mitchell Marsh', 'Steve Smith', 'Glenn Maxwell',
            'Josh Inglis', 'Tim David', 'Marcus Stoinis', 'Pat Cummins',
            'Mitchell Starc', 'Adam Zampa', 'Josh Hazlewood']
}
BUCKETS = ('0-5', '6-10', '11+')
OVERS = 20


def points(bucket, runs):
    actual = 0 if runs < 6 else 1 if runs < 11 else 2
    return (10, 3, 0)[abs(BUCKETS.index(bucket) - actual)]


def initial(game=1, first=None):
    team, other = ('IND', 'AUS') if first is None else ('AUS', 'IND')
    return dict(game=game, innings=1 if first is None else 2, team=team, other=other,
                first=first, runs=0, wickets=0, legal=0, wide=0, overs='0.0', rate=0,
                strike=0, partner=1, overRuns=0, recent=[], done=False, result='',
                batting=[dict(name=n, runs=0, balls=0, fours=0, sixes=0, out=False)
                         for n in TEAMS[team]], bowling={})


def advance(s):
    if not s['done']:
        return s
    if s['innings'] == 2:
        return initial(s['game'] + 1)
    return initial(s['game'], {k: s[k] for k in (
        'team', 'runs', 'wickets', 'overs', 'rate', 'wide', 'batting', 'bowling')})


def upcoming(s):
    """Only the immediately following unstarted over can be chosen."""
    if s['done']:
        if s['innings'] == 2:
            return None
        return dict(game=s['game'], innings=2, over=1)
    current = s['legal'] // 6 + 1
    if s['legal'] % 6 or (s['recent'] and s['recent'][-1] == 'Wd'):
        current += 1
    if current > OVERS:
        return None
    return dict(game=s['game'], innings=s['innings'], over=current)


def deliver(s, seq, event=None):
    """Mutate a private copy of the active innings. Store it only on commit."""
    if s['done']:
        raise ValueError('Innings already complete')
    if event is None:
        event = random.choices([0, 1, 2, 3, 4, 6, 'W', 'Wd'],
                               weights=[32, 34, 11, 1, 11, 4, 4, 3])[0]
    over, offset = divmod(s['legal'], 6)
    if offset == 0 and (not s['recent'] or s['recent'][-1] != 'Wd'):
        s.update(recent=[], overRuns=0)
    name = TEAMS[s['other']][10 - over % 5]
    bowler = s['bowling'].setdefault(name, dict(balls=0, runs=0, wickets=0))
    batter = s['batting'][s['strike']]
    legal, wicket = event != 'Wd', event == 'W'
    runs = (0 if wicket else event) if legal else 1
    s['runs'] += runs
    s['overRuns'] += runs
    s['recent'].append(str(event))
    bowler['runs'] += runs
    if legal:
        s['legal'] += 1
        bowler['balls'] += 1
        batter['balls'] += 1
        batter['runs'] += runs
        batter['fours'] += int(runs == 4)
        batter['sixes'] += int(runs == 6)
        if wicket:
            batter['out'] = True
            s['wickets'] += 1
            bowler['wickets'] += 1
            if s['wickets'] < 10:
                s['strike'] = s['wickets'] + 1
        if runs % 2:
            s['strike'], s['partner'] = s['partner'], s['strike']
    else:
        s['wide'] += 1
    end = legal and offset == 5
    if end:
        s['strike'], s['partner'] = s['partner'], s['strike']
    s['overs'] = '%d.%d' % divmod(s['legal'], 6)
    s['rate'] = round(6 * s['runs'] / s['legal'], 2) if s['legal'] else 0
    chased = s['innings'] == 2 and s['runs'] > s['first']['runs']
    s['done'] = chased or s['wickets'] == 10 or s['legal'] == OVERS * 6
    if s['done']:
        if s['innings'] == 1:
            s['result'] = f"AUS need {s['runs'] + 1} to win"
        elif chased:
            s['result'] = f"AUS win by {10 - s['wickets']} wicket{'s' if s['wickets'] != 9 else ''}"
        else:
            margin = s['first']['runs'] - s['runs']
            s['result'] = f"IND win by {margin} run{'s' if margin != 1 else ''}" if margin else 'Match tied'
    ball = dict(type='ball', matchId='demo', seq=seq, game=s['game'], innings=s['innings'],
                over=over+1, ball=offset+1, label=f'{over}.{offset+1}' if legal else f'{over}.{offset} wd',
                event=str(event), runs=runs, wicket=wicket, legal=legal, batter=batter['name'],
                bowler=name, team=s['team'], overRuns=s['overRuns'], complete=end or s['done'],
                inningsEnd=s['done'], timestamp=int(time()*1000),
                score={k: s[k] for k in ('runs', 'wickets', 'overs', 'rate', 'legal')})
    return ball
