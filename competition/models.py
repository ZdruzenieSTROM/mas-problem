from datetime import timedelta
from typing import Optional

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.storage import FileSystemStorage
from django.core.mail import EmailMessage
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Count, Exists, Q
from django.db.models.fields import BooleanField
from django.template.loader import render_to_string
from django.utils.timezone import now
from unidecode import unidecode

from competition.invoice_handler import InvoiceItem, InvoiceSession

# Create your models here.

User = get_user_model()  # Neviem ci bude stacit django USer model pr9padne si ho uprav


class Grade(models.Model):
    """Školský ročník"""
    class Meta:
        verbose_name = 'Školský ročník'
        verbose_name_plural = 'Školské ročníky'

    verbose_name = models.CharField(max_length=50)
    shortcut = models.CharField(max_length=5)

    def __str__(self):
        return self.shortcut


class Game(models.Model):
    """Hra"""
    class Meta:
        get_latest_by = 'end'
        verbose_name = 'Súťaž'
        verbose_name_plural = 'Súťaže'

    name = models.CharField(max_length=128)
    start = models.DateTimeField()
    end = models.DateTimeField()
    registration_start = models.DateTimeField(
        verbose_name='Začiatok registrácie')
    registration_end = models.DateTimeField(verbose_name='Koniec registrácie')
    max_session_duration = models.DurationField(
        verbose_name='Maximálny čas riešenia')
    results_public = models.BooleanField(
        default=False, verbose_name='Zverejniť výsledky')
    price = models.DecimalField(
        verbose_name='Účastnícky poplatok', decimal_places=2, max_digits=5)
    number_of_competitor_with_certificate = models.PositiveSmallIntegerField(
        verbose_name='Počet prvých miest s diplomom s miestom', default=3)
    publication = models.FileField(
        null=True, blank=True, verbose_name='Brožúra', upload_to='public')
    pdf_results = models.FileField(
        null=True, blank=True, verbose_name='PDF výsledkovka', upload_to='public')

    def create_game(levels):
        game = Game.objects.create(
            name='TO DO',
            results_public=False
        )
        previous_level = None
        for i, level in enumerate(levels):
            previous_level = Level.objects.create(
                game=game,
                order=i+1,
                previous_level=previous_level
            )
            for problem, solution in zip(level['problems'], level['results']):
                Problem.objects.create(
                    level=previous_level,
                    text=problem,
                    solution=solution
                )

        return game

    def number_of_participants(self):
        return self.competitor_set.filter(started_at__isnull=False).count()

    def get_finish_time(self, competitor):
        """Čas kedy musí hráč hru ukončiť"""
        return min(competitor.started_at+self.max_session_duration, self.end)  # TODO: what if started_at is None

    def start_or_continue_game(self, competitor):
        if competitor.started_at is not None:
            competitor.started_at = now()

    @classmethod
    def get_current_registration(cls):
        return cls.objects.filter(registration_start__lte=now(), registration_end__gte=now()).get()

    @classmethod
    def get_current(cls):
        return cls.objects.filter(registration_start__lte=now()).latest()

    def is_user_registered(self, user):
        return self.competitor_set.filter(user=user).exists()

    def is_active(self):
        return self.is_started() and not self.is_finished()

    def is_started(self):
        return self.start <= now()

    def is_finished(self):
        return self.end < now()

    def is_registration_active(self):
        return self.registration_start <= now() < self.registration_end
    
    def is_free(self):
        return self.price == 0

    def __str__(self):
        return self.name


class Level(models.Model):
    """úroveň príkladov"""
    class Meta:
        verbose_name = 'Úroveň'
        verbose_name_plural = 'Úrovne'

    game = models.ForeignKey(
        Game, on_delete=models.CASCADE, related_name='levels')
    order = models.IntegerField()
    previous_level = models.ForeignKey(
        'Level', on_delete=models.SET_NULL, null=True, blank=True, related_name='levels')

    def unlocked(self, competitor):
        """Vráti či súťažiaci má odomknutý level"""
        if self.previous_level is None:
            return self.game == competitor.game
        try:
            level_settings = CompetitorGroupLevelSettings.get_settings(
                competitor, self)
        except:
            return False
        return level_settings.is_starting_level() or (
            self.previous_level.number_of_solved(
                competitor) >= level_settings.num_to_unlock
            and self.game == competitor.game
        )

    def number_of_solved(self, competitor):
        """Počet vyriešených úloh"""
        return Problem.objects.annotate(
            num_correct=Count('submissions', filter=Q(
                submissions__competitor=competitor, submissions__correct=True))
        ).filter(
            level=self,
            num_correct__gte=1
        ).count()

    @staticmethod
    def number_to_letter(number: Optional[int]) -> str:
        if number is None:
            return '-'
        return chr(ord('A')-1+number)

    def level_letter(self):
        """Converts order to letter"""
        return self.number_to_letter(self.order)

    def next_level(self):
        """Vráti následujúci level"""
        try:
            return Level.objects.get(previous_level=self)
        except Level.DoesNotExist:
            return None

    def is_visible_for_competitor(self, competitor):
        try:
            CompetitorGroupLevelSettings.get_settings(competitor, self)
            return self.game == competitor.game
        except CompetitorGroupLevelSettings.DoesNotExist:
            return False

    def __str__(self):
        return f'{self.game} - Úroveň {self.level_letter()}.'

    def __lt__(self, other):
        return self.order < other.order


class Problem(models.Model):
    """Úloha"""
    class Meta:
        verbose_name = 'Úloha'
        verbose_name_plural = 'Úlohy'
        ordering = ['level', 'order']

    level = models.ForeignKey(
        Level, on_delete=models.CASCADE, related_name='problems', verbose_name='Level')
    text = models.TextField(verbose_name='Zadanie')
    order = models.PositiveSmallIntegerField(
        null=True, verbose_name='Poradie úlohy v úrovni')
    image = models.ImageField(null=True, blank=True, verbose_name='Obrázok', upload_to='problems')
    solution = models.CharField(max_length=25, verbose_name='Správna odpoveď')

    def image_visible_for(self, user) -> bool:
        """Či môže používateľ vidieť obrázok úlohy (zadanie nesmie uniknúť pred hrou)"""
        game = self.level.game
        if user.is_staff or game.is_finished():
            return True
        if not user.is_authenticated or not game.is_started():
            return False
        try:
            competitor = Competitor.get_competitor(user, game)
        except Competitor.DoesNotExist:
            return False
        if not competitor.started():
            return False
        # Rovnaké obmedzenie úrovní ako v GameView - len úrovne skupiny súťažiaceho
        try:
            group = CompetitorGroup.get_group_from_competitor(competitor)
        except CompetitorGroup.DoesNotExist:
            return False
        if not group.start_level.order <= self.level.order <= group.end_level.order:
            return False
        return self.level.unlocked(competitor)

    def correctly_submitted(self, competitor):
        """Vráti či súťažiaci správne odovzdal daný príklad"""
        return Submission.objects.filter(problem=self, competitor=competitor, correct=True).exists()

    def check_answer(self, answer):
        """Skontroluje odpoveď"""
        def normalize_answer(text: str) -> str:
            return unidecode(text).lower().strip()
        return normalize_answer(self.solution) == normalize_answer(answer)

    def can_submit(self, competitor):
        return (
            self.level.unlocked(competitor)
            and not self.correctly_submitted(competitor)
            and not self.get_timeout(competitor) > timedelta(0)
            and not competitor.finished()
        )

    def competitor_submissions(self, competitor):
        return self.submissions.filter(competitor=competitor)

    def get_timeout(self, competitor):
        """Return timeout"""
        submission = self.submissions.filter(
            competitor=competitor, correct=False)
        if submission.count() < 2:
            return timedelta(0)
        time_of_last_submission = submission.order_by(
            '-submitted_at')[0].submitted_at
        return time_of_last_submission + timedelta(seconds=60) - now()

    def average_correct_submission_time(self):
        correct_submissions = self.submissions.filter(correct=True).all()
        if correct_submissions.count() == 0:
            return None
        return timedelta(seconds=sum(submission.time_after_start().seconds for submission in correct_submissions)/correct_submissions.count())

    def average_correct_submission(self):
        """Priemerný počet pokusov, na ktorý súťažiaci úlohu správne vyriešili"""
        correct_submissions = self.submissions.filter(correct=True)
        num_correct = correct_submissions.count()
        if num_correct == 0:
            return None
        # Po správnej odpovedi už súťažiaci nemôže odovzdávať, takže všetky
        # odovzdania riešiteľov sú pokusy až po správnu odpoveď vrátane.
        num_attempts = self.submissions.filter(
            competitor__in=correct_submissions.values('competitor')).count()
        return round(num_attempts / num_correct, 2)

    def number_submissions(self):
        allowed_grades = set()
        for group in self.level.setting_groups.all():
            for grade in group.competitor_group.grades.all():
                allowed_grades.add(grade)
        return Competitor.objects.filter(game=self.level.game, grade__in=allowed_grades).count()

    def __str__(self):
        if self.order is not None:
            return f'{self.level.game} - {self.level.level_letter()} - {self.order}'
        else:
            return f'{self.level.game} - {self.level.level_letter()} - {self.text[:min(20,len(self.text))]}'


class Competitor(models.Model):
    """Súťažiaci"""
    class Meta:
        verbose_name = 'Súťažiaci'
        verbose_name_plural = 'Súťažiaci'

    user = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name='competitor_set')
    # Nechajme zatial ako text, časom prepojíme asi v backendom stránky
    first_name = models.CharField(max_length=64)
    last_name = models.CharField(max_length=64)
    school = models.CharField(max_length=128)
    grade = models.ForeignKey(Grade, on_delete=models.SET_NULL, null=True)
    game = models.ForeignKey(Game, on_delete=models.CASCADE, null=True)
    phone_regex = RegexValidator(
        regex=r'^\+?1?\d{9,15}$',
        message="Phone number must be entered in the format: '+999999999'. Up to 15 digits allowed."
    )
    phone_number = models.CharField(
        validators=[phone_regex], max_length=17, blank=True)  # Validators should be a list
    started_at = models.DateTimeField(null=True, blank=True)
    address = models.CharField(max_length=256, blank=True)
    legal_representative = models.CharField(max_length=128)
    certificate = models.FileField(null=True, blank=True, upload_to='diplomy')

    def __str__(self):
        return f'{self.first_name} {self.last_name}'

    def start(self):
        self.started_at = now()
        self.save()

    def started(self):
        return self.started_at is not None

    def finished(self):
        return self.game.is_active() and self.started() and self.game.get_finish_time(self) < now()

    @classmethod
    def get_competitor(cls, user, game):
        return cls.objects.filter(user=user, game=game).get()

    def to_invoice_dict(self):
        return {
            'o_name': f'{self.first_name} {self.last_name}',
            'o_email': self.user.email,
        }

    @property
    def paid(self):
        return hasattr(self, 'payment') and self.payment.paid


class Submission(models.Model):
    """Odvozdanie riešenia"""
    class Meta:
        verbose_name = 'Odpoveď na úlohu'
        verbose_name_plural = 'Odpovede na úlohy'
        ordering = ['submitted_at']
        get_latest_by = 'submitted_at'

    problem = models.ForeignKey(
        Problem, on_delete=models.CASCADE, verbose_name='Úloha', related_name='submissions')
    competitor = models.ForeignKey(
        Competitor, on_delete=models.CASCADE, verbose_name='Súťažiaci', related_name='submissions')
    competitor_answer = models.CharField(
        max_length=25, verbose_name='Odovzdaná odpoveď')
    submitted_at = models.DateTimeField(verbose_name='Odovzdané o')
    correct = models.BooleanField(verbose_name='Správne')

    def time_after_start(self):
        return self.submitted_at-self.competitor.started_at

    def related_submissions(self):
        return Submission.objects.filter(problem=self.problem, competitor=self.competitor).all()


class ResultGroup(models.Model):
    """Skupina pre tvorbu výsledkov. 
    Výsledkovky budú zoskupená opodľa týchto skupín ročníkov"""
    class Meta:
        verbose_name = 'výsledková skupina'
        verbose_name_plural = 'výsledkové skupiny'

    name = models.CharField(
        max_length=128, verbose_name='Názov skupiny (vo výsledkovke)')
    game = models.ForeignKey(
        Game, on_delete=models.CASCADE, related_name='result_groups')
    grades = models.ManyToManyField(Grade)


class CompetitorGroup(models.Model):
    """Skupina ročníkov pre nastavenie hry"""
    class Meta:
        verbose_name = 'Skupina ročníkov pre hru'
        verbose_name_plural = 'Skupiny ročníkov pre hru'

    game = models.ForeignKey(Game, on_delete=models.CASCADE)
    grades = models.ManyToManyField(Grade)
    start_level = models.ForeignKey(
        Level, on_delete=models.CASCADE, related_name='groups_starting')
    end_level = models.ForeignKey(
        Level, on_delete=models.CASCADE, related_name='groups_ending')


    def __str__(self):
        return f"{self.game} - {','.join([str(grade) for grade in self.grades.all()])}"

    @classmethod
    def get_group_from_competitor(cls, competitor: Competitor):
        return cls.objects.get(grades=competitor.grade, game=competitor.game)


class CompetitorGroupLevelSettings(models.Model):
    """Nastavenie postupových podmienok z levelu"""
    class Meta:
        verbose_name = 'postupové podmienky'
        verbose_name_plural = 'postupové podmienky'

    level = models.ForeignKey(
        Level, on_delete=models.CASCADE, related_name='setting_groups')
    competitor_group = models.ForeignKey(
        CompetitorGroup, on_delete=models.CASCADE, related_name='setting_groups')
    num_to_unlock = models.PositiveSmallIntegerField(
        verbose_name='Počet úloh z predhádzajúceho levelu na odomknutie')

    def is_starting_level(self) -> bool:
        """Level je začiatočný pre danú skupinu"""
        return self.level == self.competitor_group.start_level

    @classmethod
    def get_settings(cls, competitor, level):
        return cls.objects.get(
            competitor_group=CompetitorGroup.get_group_from_competitor(
                competitor),
            level=level
        )


class Payment(models.Model):
    """Platby"""
    class Meta:
        verbose_name = 'platba'
        verbose_name_plural = 'platby'

    amount = models.DecimalField(
        verbose_name='suma', decimal_places=2, max_digits=5)
    competitor = models.OneToOneField(Competitor, on_delete=models.CASCADE)
    invoice_code = models.CharField(max_length=100, null=True, blank=True)
    payment_reference_number = models.CharField(
        max_length=32, null=True, blank=True)
    paid = models.BooleanField(default=False)

    def create_invoice(self):
        """Vytvorenie faktúry"""
        invoice_session = InvoiceSession()
        game = self.competitor.game
        item = InvoiceItem(
            f'Účastnícky poplatok za {game.name}',
            'ks', game.price)
        self.invoice_code, self.payment_reference_number = invoice_session.create_invoice(
            self.competitor.to_invoice_dict(),
            {item: 1},
            game.start
        )
        self.save()

    def send_invoice(self):
        """Zaslanie informácií k platbe"""
        if not settings.FAKTURY_ENABLED:
            return

        if self.invoice_code is None:
            self.create_invoice()
        invoice_session = InvoiceSession()
        invoice_content = invoice_session.get_invoice(self.invoice_code)
        mail = EmailMessage(
            subject=f'{self.competitor.game.name} - Informácie k platbe',
            body=render_to_string('competition/invoice_email.html', {
                                  'competitor': self.competitor, 'game': self.competitor.game}),
            from_email='noreply@strom.sk',
            to=[self.competitor.user.email],
        )
        mail.attach('faktura.pdf', invoice_content,
                    mimetype='application/pdf')
        mail.send()


class UTMinfo(models.Model):
    """Informácie o tom odkiaľ prišiel užívateľ na náš web"""
    class Meta:
        verbose_name = 'UTM info'
        verbose_name_plural = 'UTM info'
    source = models.CharField(max_length=64, null=True, blank=True)
    medium = models.CharField(max_length=64, null=True, blank=True)
    campaign = models.CharField(max_length=64, null=True, blank=True)
    content = models.CharField(max_length=64, null=True, blank=True)
    timestamp = models.DateTimeField(auto_now=True, editable=False)
