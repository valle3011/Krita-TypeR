# -*- coding: utf-8 -*-
"""What changed in each version, and which of it a user has not seen yet.

A Krita plugin updates by having its files overwritten, so there is no moment
at which anything could announce itself. The docker therefore compares the
version it ships with against the last one it recorded having shown, and the
first time Krita is started after an update it says what is new.

Kept Qt-free and apart from the docker so the list is easy to extend and the
"which entries are new" rule can be tested on its own. Entries are newest
first, and each carries both interface languages, like the rest of the plugin.
"""

#: [(version, {lang: [line, ...]}), ...] - newest first.
CHANGELOG = [
    ("1.25.2", {
        "en": [
            "The preview's checkerboard follows the colour of the text. "
            "It was a light grey one with a comment over it claiming it "
            "showed light and dark text equally well, which it does not: "
            "white text on it is invisible, and a page lettered in white "
            "is an ordinary page. What meets the backdrop decides - the "
            "outermost outline when the text has one, the fill when it "
            "has not - so white text inside a black outline keeps the "
            "light check, where it reads exactly as it does on the page.",
            "Auto size now works with a plain rectangular marquee. It "
            "used to be off there on purpose: an ellipse or a wand "
            "describes the balloon, a rectangle dragged round one does "
            "not, and fitting to the rectangle comes out a third too big "
            "- so the size fell back to the Max size cap, which from the "
            "outside looks like auto size doing nothing. The balloon can "
            "be read out of the page now, with the same trace that tells "
            "a balloon from a caption box in BubblR: measured against a "
            "finished chapter, 1.04 of the size the letterer chose "
            "against 1.36 for the rectangle. Where there is no rim to "
            "follow - a page with its text still on it, a rectangle over "
            "open art - nothing changes. The page is read once per "
            "selection, not per keystroke.",
            "Setting the size by hand switches auto size off. With it on, "
            "the size comes from the balloon and the Style tab's field is "
            "not used at all, so typing in it did nothing: the cards "
            "redrew and the number was ignored. Now typing one means what "
            "it looks like it means, and the status line says so. A "
            "preset or a batched row writing into the same field leaves "
            "the automatic alone.",
        ],
        "de": [
            "Das Karo hinter der Vorschau richtet sich nach der "
            "Textfarbe. Es war ein helles Grau, mit einem Kommentar "
            "darüber, es zeige helle und dunkle Schrift gleich gut — was "
            "es nicht tut: weiße Schrift darauf ist unsichtbar, und eine "
            "in Weiß gesetzte Seite ist eine ganz normale Seite. "
            "Entscheidend ist, was dem Hintergrund begegnet: die äußerste "
            "Kontur, wenn der Text eine hat, sonst die Füllung. Weiße "
            "Schrift in schwarzer Kontur bleibt deshalb auf dem hellen "
            "Karo, wo sie sich liest wie auf der Seite.",
            "Die Auto-Größe arbeitet jetzt auch mit einem schlichten "
            "Rechteck. Vorher war sie dort absichtlich aus: eine Ellipse "
            "oder ein Zauberstab beschreibt die Blase, ein darumgezogenes "
            "Rechteck nicht, und auf das Rechteck gefittet kommt der Text "
            "ein Drittel zu groß — also fiel die Größe auf „Max size\" "
            "zurück, was von außen aussieht, als täte die Automatik "
            "nichts. Die Blase lässt sich inzwischen aus der Seite lesen, "
            "mit derselben Nachzeichnung, die in BubblR Blase von "
            "Kastentext unterscheidet: an einem fertigen Kapitel gemessen "
            "1,04 der Größe, die der Letterer gewählt hat, gegen 1,36 "
            "beim Rechteck. Wo es keinen Rand zu verfolgen gibt — eine "
            "Seite, die ihre Schrift noch hat, ein Rechteck über offenem "
            "Bild —, ändert sich nichts. Die Seite wird einmal pro "
            "Auswahl gelesen, nicht pro Tastendruck.",
            "Eine von Hand gesetzte Größe schaltet die Auto-Größe ab. Mit "
            "ihr an kommt die Größe aus der Blase und das Feld im "
            "Style-Tab wird gar nicht benutzt — tippen tat also nichts: "
            "die Karten zeichneten sich neu, die Zahl blieb liegen. Jetzt "
            "bedeutet das Tippen, wonach es aussieht, und die Statuszeile "
            "sagt es. Ein Preset oder eine Batch-Zeile, die in dasselbe "
            "Feld schreibt, lässt die Automatik in Ruhe.",
        ],
    }),
    ("1.25.1", {
        "en": [
            "Before a page run, a line whose length does not match the "
            "size of the balloon it would go into is reported. The count "
            "test catches a pairing that is short or long; it cannot see "
            "one that has the right number and has slipped by one, where "
            "every pair looks plausible on its own and the whole page is "
            "wrong. Text length against balloon size does see it - not as "
            "a rule per pair, because two words in a big balloon is "
            "ordinary, but as an order across the page. The threshold was "
            "measured rather than chosen: on nine pages of a finished "
            "chapter, with the balloons the detector finds and the lines "
            "the letterer really put in them, it cried wolf on one page "
            "and caught eight of the nine pairings that were deliberately "
            "shifted by one. It stays quiet under four pairs and when the "
            "balloons are all much of a size, because then their size "
            "says nothing about which line belongs where.",
        ],
        "de": [
            "Vor einem Seitenlauf wird gemeldet, wenn eine Zeile nicht "
            "zur Größe der Blase passt, in die sie käme. Die "
            "Anzahlprüfung fängt eine Paarung, die zu kurz oder zu lang "
            "ist; eine, die die richtige Anzahl hat und um eins "
            "verrutscht ist, sieht sie nicht — dort wirkt jedes Paar für "
            "sich plausibel und die ganze Seite ist falsch. Textlänge "
            "gegen Blasengröße sieht es: nicht als Regel pro Paar, denn "
            "zwei Wörter in einer großen Blase sind alltäglich, sondern "
            "als Reihenfolge über die Seite. Die Schwelle ist gemessen, "
            "nicht gewählt: auf neun Seiten eines fertigen Kapitels, mit "
            "den Blasen, die der Detektor findet, und den Zeilen, die der "
            "Letterer wirklich hineingesetzt hat, schlug sie auf einer "
            "Seite unnötig an und fing acht von neun absichtlich um eins "
            "verschobenen Paarungen. Unter vier Paaren und bei lauter "
            "gleich großen Blasen schweigt sie, denn dann sagt die Größe "
            "nichts darüber, welche Zeile wohin gehört.",
        ],
    }),
    ("1.25", {
        "en": [
            "BubblR can put the balloons in panel order. Which panel a "
            "balloon is in decides the reading sequence far better than "
            "its position alone: measured against a finished chapter, 92 "
            "% of the balloons come out in the order the letterer used, "
            "against 80 % without. It is OFF by default, and the reason "
            "is the clock rather than the quality: the panel model is "
            "loaded afresh for every call, measured at 52 seconds a page, "
            "and the detection waits for it - which from the outside is "
            "Krita hanging. Switch it on in the BubblR tab for a page "
            "that came out badly ordered. Without the model installed it "
            "does nothing at all.",
            "The finds the detector was unsure about are drawn with a "
            "dashed border, and one button throws them all out. This is "
            "the thing a page run lives or dies by: one balloon too many "
            "shifts every line after it. Measured on a finished chapter, "
            "a run that fills every balloon it is offered puts 22 % of "
            "the lines in the balloon the letterer used - the sequence is "
            "not what is wrong with it, the count is. Raising the "
            "detection threshold instead doubles that to 48 % and loses a "
            "third of the lines to balloons nobody finds any more, so the "
            "decision stays yours and this makes it one click.",
            "After a run the assignment table says what happened to each "
            "balloon: the size it was set at, or why it was left out. A "
            "size far from the rest of the page is marked - the median "
            "size the fitter picks is the one a letterer picks, but only "
            "about half land within a tenth of it, so the outliers are "
            "where looking pays. It used to say \"11 placed, 1 skipped\" "
            "and leave you to find which.",
            "The selection no longer runs past the balloon on a page that "
            "still has its text. Growing the box out to the balloon's "
            "edge is for a CLEANED page, where the box marks the place "
            "the writing used to be; on a raw page the box already IS the "
            "balloon, and the white paper around the balloons was "
            "something for the growth to run into - measured, up to 2.75 "
            "times the box. Two things stop it: a box that is nearly all "
            "white may grow (0.86-0.97 of itself on a cleaned page "
            "against 0.65-0.88 on a raw one), and an edge is only an edge "
            "where a scan line actually met something dark.",
            "Experimental: Batch across several pages. It adds a Next "
            "page button to the batch window that opens the following "
            "file and carries the window over. Off by default, and a page "
            "stays the unit either way - nothing is saved for you, and a "
            "page with unsaved changes stops the move.",
            "A key that is already taken asks instead of deciding for "
            "you. One of TypeR's own keys used to refuse the new binding "
            "with a message, a preset key took it and said so afterwards, "
            "and a preset key was never checked against TypeR's own at "
            "all - so it could be bound to something the built-in handler "
            "eats first. Now both say what has the key and where, and yes "
            "frees the old binding while no leaves everything alone. The "
            "same key in another manga is neither: that is what preset "
            "keys are for.",
        ],
        "de": [
            "BubblR kann die Blasen nach Panels ordnen. In welchem Panel "
            "eine Blase sitzt, entscheidet die Lesereihenfolge weit "
            "besser als ihre Lage allein: an einem fertigen Kapitel "
            "gemessen kommen 92 % in der Reihenfolge heraus, die der "
            "Letterer benutzt hat, gegen 80 % ohne. Es ist standardmäßig "
            "AUS, und der Grund ist die Uhr, nicht die Qualität: das "
            "Panel-Modell wird bei jedem Aufruf neu geladen, gemessen 52 "
            "Sekunden pro Seite, und die Erkennung wartet darauf - von "
            "außen sieht das aus, als hinge Krita. Für eine schlecht "
            "geordnete Seite im BubblR-Reiter einschalten. Ohne "
            "installiertes Modell passiert ohnehin nichts.",
            "Funde, bei denen der Detektor unsicher war, sind gestrichelt "
            "gezeichnet, und ein Knopf wirft sie alle raus. Daran hängt "
            "ein Seitenlauf: eine Blase zu viel verschiebt jede Zeile "
            "danach. An einem fertigen Kapitel gemessen setzt ein Lauf, "
            "der jede angebotene Blase füllt, 22 % der Zeilen in die "
            "Blase, die der Letterer genommen hat - nicht die Reihenfolge "
            "ist das Problem, sondern die Anzahl. Die Erkennungsschwelle "
            "hochzudrehen verdoppelt das zwar auf 48 %, kostet aber ein "
            "Drittel der Zeilen an Blasen, die dann niemand mehr findet. "
            "Also bleibt die Entscheidung bei dir, und das hier macht sie "
            "zu einem Klick.",
            "Nach einem Lauf sagt die Zuordnungstabelle, was mit jeder "
            "Blase passiert ist: mit welcher Größe sie gesetzt wurde, "
            "oder warum sie ausgelassen wurde. Eine Größe, die weit vom "
            "Rest der Seite abweicht, ist markiert - im Median trifft der "
            "Fitter die Größe des Letterers, aber nur etwa die Hälfte "
            "landet innerhalb eines Zehntels davon. Vorher stand da „11 "
            "gesetzt, 1 übersprungen\" und das Suchen blieb dir.",
            "Die Auswahl läuft nicht mehr über die Blase hinaus, wenn die "
            "Seite ihre Schrift noch hat. Den Kasten bis an den "
            "Blasenrand wachsen zu lassen ist für eine GECLEANTE Seite "
            "gedacht, wo er nur die frühere Stelle der Schrift markiert; "
            "auf einem Raw ist der Kasten schon die Blase, und das weiße "
            "Papier ringsum war etwas, in das die Ausdehnung hineinlaufen "
            "konnte - gemessen bis zum 2,75-fachen des Kastens. Zwei "
            "Dinge halten das auf: wachsen darf nur ein Kasten, der fast "
            "ganz weiß ist (0,86-0,97 auf einer gecleanten Seite gegen "
            "0,65-0,88 auf einem Raw), und eine Kante gilt nur dort als "
            "Kante, wo eine Messlinie wirklich auf etwas Dunkles gestoßen "
            "ist.",
            "Experimentell: Batch über mehrere Seiten. Gibt dem "
            "Batch-Fenster einen Knopf „Nächste Seite\", der die folgende "
            "Datei öffnet und das Fenster mitnimmt. Standardmäßig aus, "
            "und die Einheit bleibt so oder so die Seite - gespeichert "
            "wird nichts für dich, und eine Seite mit ungesicherten "
            "Änderungen hält den Wechsel an.",
            "Eine belegte Taste fragt, statt für dich zu entscheiden. "
            "TypeRs eigene Tasten haben die neue Belegung bisher mit "
            "einer Meldung verweigert, eine Preset-Taste hat sie sich "
            "genommen und es hinterher gesagt - und eine Preset-Taste "
            "wurde nie gegen TypeRs eigene geprüft, konnte also auf einer "
            "Taste landen, die der eingebaute Handler vorher wegschnappt. "
            "Jetzt sagen beide, was die Taste hat und wo, und „Ja\" nimmt "
            "sie dem alten Besitzer weg, „Nein\" lässt alles stehen. "
            "Dieselbe Taste in einem anderen Manga ist keins von beidem: "
            "dafür sind Preset-Tasten da.",
        ],
    }),
    ("1.24.2", {
        "en": [
            "The shape you pick in TextShapR really does stay picked. It "
            "was meant to since 1.9 and had been quietly failing: the "
            "re-fit that holds the line breaks while only the size is "
            "searched was still being handed one padding number after "
            "padding learned to differ sideways from up-and-down, the "
            "arithmetic raised, and the guard around it read that as "
            "\"does not fit\" and dropped the pin - on every refresh. Your "
            "shape then survived only when the generator happened to "
            "offer it again, which is why making the text smaller lost it "
            "and making it bigger usually did not. Now the size gives way "
            "instead of the shape: pick a card and it is re-fitted "
            "smaller until it fits, with the size on the card, and a box "
            "too small to hold it at all keeps your pick for when there "
            "is room again. The mode buttons still drop it, because that "
            "is what they are for.",
        ],
        "de": [
            "Die Form, die du in TextShapR wählst, bleibt wirklich "
            "gewählt. So war es seit 1.9 gemeint und es scheiterte still: "
            "dem Neueinpassen, das die Umbrüche hält und nur die Größe "
            "sucht, wurde weiterhin eine einzelne Polsterungszahl "
            "gereicht, nachdem die Polsterung seitlich anders sein darf "
            "als oben und unten. Die Rechnung warf einen Fehler, die "
            "Absicherung darum las ihn als „passt nicht\" und warf den "
            "Merker weg - bei jeder Aktualisierung. Deine Form überlebte "
            "dann nur, wenn der Generator sie zufällig erneut vorschlug, "
            "weshalb kleinerer Text sie verlor und größerer meist nicht. "
            "Jetzt gibt die Größe nach statt der Form: eine gewählte "
            "Karte wird so weit verkleinert, bis sie passt, die Größe "
            "steht auf der Karte, und eine Blase, in die sie gar nicht "
            "passt, behält deine Wahl für später. Die Mode-Knöpfe werfen "
            "sie weiterhin weg, dafür sind sie da.",
        ],
    }),
    ("1.24.1", {
        "en": [
            "A mark you throw away with a right-click stays thrown away. "
            "It went out of the list and the watcher put it straight "
            "back: the region is still inside the document's selection, "
            "and anything that changed the selection afterwards - the "
            "next stroke, a click on the canvas, the docker selecting a "
            "balloon - made it look like a mark nobody had seen yet. What "
            "you got was a box that could not be removed, only "
            "un-numbered. The ones you threw away are remembered now; "
            "Start over forgets them again, so the same balloon can be "
            "marked afresh.",
        ],
        "de": [
            "Eine Marke, die du mit Rechtsklick wegwirfst, bleibt weg. "
            "Sie flog aus der Liste und der Wächter legte sie sofort "
            "wieder an: die Fläche steckt ja noch in der Auswahl des "
            "Dokuments, und alles, was die Auswahl danach veränderte - "
            "der nächste Strich, ein Klick auf die Leinwand, der Docker, "
            "der eine Blase auswählt -, ließ sie wie eine Marke aussehen, "
            "die noch niemand gesehen hat. Übrig blieb ein Kasten, der "
            "sich nicht entfernen ließ, sondern nur seine Nummer verlor. "
            "Die weggeworfenen werden jetzt gemerkt; „Start over\" "
            "vergisst sie wieder, dieselbe Blase lässt sich also neu "
            "markieren.",
        ],
    }),
    ("1.24", {
        "en": [
            "BubblR is no longer hidden. The tab finds the speech bubbles "
            "on a page, numbers them in reading order and hands them to "
            "the Batch tab, so a whole page can be lettered in one run "
            "instead of bubble by bubble. It is honest work, not magic: "
            "on a finished chapter it found 15 of 15 balloons on one page "
            "and around two things per ten pages that are not balloons at "
            "all - a title logo, a white flash behind an effect. Look at "
            "the numbered preview before you let a run go, and "
            "right-click a box to drop it. The detector is only told "
            "where text sits; nothing is written to the page until you "
            "start the run, and the whole run is one undo.",
            "The detector reads 16-bit pages. It used to refuse them "
            "outright - only 8-bit RGBA or grayscale documents work - "
            "which made it useless on a whole run of chapters for no "
            "reason: it works from a grey copy of the page either way.",
            "A speech bubble is fitted as an ellipse and a caption box as "
            "a rectangle, decided by tracing the balloon's own outline "
            "rather than by how white the box is. On a cleaned page every "
            "balloon is empty white, so the old test called almost all of "
            "them caption boxes, the selection became a rectangle, and "
            "the text came out too big. The box is also pushed out to the "
            "balloon's edge first, because the detector learned boxes "
            "around the writing and the balloon is bigger than that. "
            "Measured against a finished chapter of real lettering, the "
            "size the plugin picks went from a third too big to the "
            "letterer's own, with nine in ten inside a quarter of it.",
            "Ctrl+Alt+B opens the page in a window of its own: this "
            "page's script lines on one side, what you marked on the "
            "other, and one button. Advanced mode widens it by the real "
            "shaper and style panels - the same widgets the tabs use, on "
            "loan - so a line can have its own font or preset without "
            "leaving the window. Clicking a line moves the docker to it.",
            "A page run has its own size range, in the Batch window. The "
            "size field in the Style tab belongs to the line you are "
            "typing and no longer reaches into a run. The smaller end is "
            "a real limit: a bubble that cannot hold the smallest size is "
            "left for you rather than filled with something nobody can "
            "read.",
            "Several outlines per text, each with its own width and "
            "colour, and padding that can differ left-to-right from "
            "top-to-bottom.",
            "Swap writes its pages through the same code as the "
            "standalone SwapR again, including its fix for a namespace "
            "that could come out as <DOC> with a prefix - a file Krita "
            "then refuses to open.",
        ],
        "de": [
            "BubblR ist nicht mehr versteckt. Der Reiter findet die "
            "Sprechblasen einer Seite, nummeriert sie in Leserichtung und "
            "übergibt sie dem Batch-Reiter, sodass eine ganze Seite in "
            "einem Durchlauf gesetzt wird statt Blase für Blase. Ehrliche "
            "Arbeit, keine Zauberei: auf einem fertigen Kapitel fand er "
            "auf einer Seite 15 von 15 Blasen und pro zehn Seiten etwa "
            "zwei Dinge, die gar keine sind - ein Titel-Logo, eine weiße "
            "Blitzfläche hinter einem Effekt. Sieh dir die nummerierte "
            "Vorschau an, bevor du einen Lauf startest, und wirf einen "
            "Kasten mit Rechtsklick weg. Der Detektor sagt nur, wo Text "
            "sitzt; auf die Seite geschrieben wird erst beim Lauf, und "
            "der ganze Lauf ist ein einziges Rückgängig.",
            "Der Detektor liest 16-Bit-Seiten. Vorher hat er sie "
            "rundheraus abgelehnt - nur 8-Bit-RGBA oder Graustufen - und "
            "war damit auf einem ganzen Kapitelblock ohne Grund "
            "unbrauchbar: er arbeitet ohnehin mit einer grauen Kopie der "
            "Seite.",
            "Eine Sprechblase wird als Ellipse gefüllt, ein Kastentext "
            "als Rechteck - entschieden daran, ob sich die Blasenkontur "
            "nachzeichnen lässt, nicht daran, wie weiß der Kasten innen "
            "ist. Auf einer gecleanten Seite ist jede Blase leer und "
            "weiß, weshalb der alte Test fast alle für Kastentexte hielt, "
            "die Auswahl ein Rechteck wurde und der Text zu groß kam. Der "
            "Kasten wächst zudem erst auf den Blasenrand, weil der "
            "Detektor Kästen um die Schrift gelernt hat und die Blase "
            "größer ist. Gegen ein fertig gesetztes Kapitel gemessen: von "
            "einem Drittel zu groß auf die Größe des Letterers selbst, "
            "neun von zehn innerhalb eines Viertels davon.",
            "Strg+Alt+B öffnet die Seite in einem eigenen Fenster: links "
            "die Skriptzeilen dieser Seite, rechts, was du markiert hast, "
            "und ein Knopf. Der erweiterte Modus stellt die echten "
            "Shaper- und Stil-Panels daneben - dieselben Bedienelemente "
            "wie in den Reitern, ausgeliehen -, sodass eine Zeile ihre "
            "eigene Schrift oder ihr eigenes Preset bekommen kann, ohne "
            "das Fenster zu verlassen. Ein Klick auf eine Zeile bewegt "
            "den Docker mit.",
            "Ein Seitenlauf hat seinen eigenen Größenbereich, im "
            "Batch-Fenster. Die Größe im Style-Reiter gehört der Zeile, "
            "die du tippst, und greift nicht mehr in einen Lauf hinein. "
            "Die Untergrenze gilt wirklich: eine Blase, in die nicht "
            "einmal die kleinste Größe passt, bleibt für dich liegen, "
            "statt unleserlich gefüllt zu werden.",
            "Mehrere Konturen pro Text, jede mit eigener Breite und "
            "Farbe, und eine Polsterung, die seitlich anders sein darf "
            "als oben und unten.",
            "Swap schreibt seine Seiten wieder durch denselben Code wie "
            "das eigenständige SwapR - mitsamt dessen Korrektur an einem "
            "Namensraum, der sonst als <DOC> mit Präfix herauskommen "
            "kann, und eine solche Datei öffnet Krita nicht mehr.",
        ],
    }),
    ("1.23", {
        "en": [
            "Ctrl+Alt+C now opens a window with three tabs: Color, "
            "Pattern and Gradient. The tab in front is the fill - "
            "picking a colour drops a pattern and picking a pattern "
            "drops the colour, because a text is filled with one or the "
            "other and a window that allowed both would only raise the "
            "question of which wins. Two things came out with it that "
            "had never worked: a pattern chosen for the text never "
            "reached the canvas at all, and a gradient would have been "
            "tiled like wallpaper instead of being fitted once across "
            "the text.",
            "The Pattern tab opens on the patterns that already exist, "
            "not on the generator. Patterns holds everything Krita has "
            "installed; Custom Pattern holds the ones you built, the "
            "ones you imported from a file, and - the way Krita's own "
            "Custom Pattern does it - one cut out of the canvas "
            "selection. Search by name, a preview at the pattern's own "
            "scale, three to a row whatever they are called, and small "
            "tiles repeated into their thumbnail instead of blown up "
            "into a grey smudge. Make your own pattern swaps in the "
            "generator, with a way back.",
            "The generator now says what it is making, not only what it "
            "looks like: Tile 16 px - 39 % ink, under the preview. Both "
            "are things you can measure on a page, which is what it "
            "takes to copy a screentone you can see. For dots, Size is "
            "now the dot's width, as it is a stripe's width and a "
            "checker cell's width. It used to be the radius, so Size 8 "
            "drew a 16 px dot and matching an existing tone was "
            "guesswork.",
            "A note on a line of the script now comes up for that line "
            "and goes away again when you leave it. The panel hung off "
            "a refresh that clicking a row in the table does not go "
            "through, so the note of the line before stayed up. A note "
            "that marks several lines now marks those lines instead of "
            "being read as a note on the whole page, and a quote that "
            "appears twenty times in a chapter gets no anchor at all "
            "rather than one across half of it.",
            "The SFX shadow has an off switch. Until now the only way "
            "to be rid of it was to bring two sliders to exactly zero "
            "on a rail with 161 positions. Off remembers where the "
            "shadow was, on puts it back.",
            "Setup can decide what happens where two SFX letters "
            "overlap. By default the nearer letter's outline cuts into "
            "the one behind it, which is the look American comics use "
            "and which surprises people who did not ask for it; merged "
            "draws every outline first and every fill after, so the "
            "letters become one shape with one outline round it. The "
            "Giongo tab's own dropdown still decides it per word, and "
            "switching the SFX type no longer quietly puts the cut "
            "look back.",
            "TextShapR can choose the size itself. It is off to begin "
            "with and only works when the selection says what shape it "
            "is, because fitting the text to the largest rectangle "
            "inside the balloon reproduces the size a letterer chose - "
            "measured against 246 finished bubbles - while a plain "
            "rectangle drawn round a balloon tells it nothing. Every "
            "card now says what size it would insert, which is the "
            "question the cards never answered.",
        ],
        "de": [
            "Strg+Alt+C öffnet jetzt ein Fenster mit drei Reitern: "
            "Farbe, Muster und Verlauf. Der Reiter, auf dem du stehst, "
            "ist die Füllung — eine Farbe zu wählen wirft das Muster "
            "weg und umgekehrt, denn ein Text ist mit dem einen oder "
            "dem anderen gefüllt, und ein Fenster, das beides erlaubt, "
            "wirft nur die Frage auf, was gewinnt. Zwei Dinge kamen "
            "dabei heraus, die nie funktioniert hatten: ein für den "
            "Text gewähltes Muster kam überhaupt nie auf die Leinwand, "
            "und ein Verlauf wäre wie Tapete gekachelt worden, statt "
            "einmal über den Text gelegt zu werden.",
            "Der Muster-Reiter öffnet mit den Mustern, die es schon "
            "gibt, nicht mit dem Generator. „Muster“ sind alle, die "
            "Krita installiert hat; „Eigene Muster“ sind die, die du "
            "gebaut oder aus einer Datei geholt hast — und, wie Kritas "
            "eigenes Custom Pattern, eins aus der Leinwandauswahl "
            "ausgeschnitten. Suche nach Namen, Vorschau in "
            "Originalgröße, drei pro Reihe, wie lang die Namen auch "
            "sind, und kleine Kacheln werden fürs Bildchen gekachelt "
            "statt zu einem grauen Fleck aufgeblasen. „Eigenes Muster "
            "bauen“ blendet den Generator ein, mit einem Weg zurück.",
            "Der Generator sagt jetzt, was er baut, nicht nur, wie es "
            "aussieht: „Kachel 16 px · 39 % Ton“ unter der Vorschau. "
            "Beides kannst du an einer Vorlage abmessen, und genau das "
            "braucht man, um ein Raster nachzubauen, das man vor sich "
            "hat. Bei Punkten ist „Größe“ jetzt die Punktbreite, so wie "
            "sie bei Streifen die Streifenbreite ist. Vorher war sie "
            "der Radius: „Größe 8“ malte einen 16 px breiten Punkt, und "
            "ein vorhandenes Raster zu treffen war Raterei.",
            "Eine Notiz zu einer Skriptzeile erscheint jetzt zu dieser "
            "Zeile und verschwindet wieder, wenn du sie verlässt. Das "
            "Feld hing an einer Auffrischung, durch die ein Klick in "
            "die Tabelle gar nicht geht — die Notiz der vorigen Zeile "
            "blieb stehen. Eine Notiz über mehrere Zeilen meint jetzt "
            "diese Zeilen, statt als Notiz zur ganzen Seite gelesen zu "
            "werden, und ein Zitat, das zwanzigmal im Kapitel vorkommt, "
            "bekommt lieber gar keinen Anker als einen über das halbe "
            "Kapitel.",
            "Der SFX-Schatten hat einen Ausschalter. Bisher wurde man "
            "ihn nur los, indem man zwei Regler auf exakt null brachte "
            "— auf einer Schiene mit 161 Positionen. Aus merkt sich, wo "
            "der Schatten war, An holt ihn zurück.",
            "In Setup lässt sich festlegen, was passiert, wo sich zwei "
            "SFX-Zeichen überlappen. Voreingestellt schneidet die "
            "Kontur des vorderen Zeichens in das dahinter — der Look "
            "amerikanischer Comics, der aber überrascht, wenn man ihn "
            "nicht bestellt hat. Zusammengefasst werden erst alle "
            "Konturen und dann alle Füllungen gezeichnet, die Zeichen "
            "werden eine Form mit einer Kontur außen herum. Das Feld im "
            "Giongo-Tab entscheidet weiterhin pro Wort, und ein "
            "Typwechsel stellt den geschnittenen Look nicht mehr "
            "heimlich zurück.",
            "TextShapR kann die Größe selbst wählen. Es ist zunächst "
            "aus und greift nur, wenn die Auswahl ihre Form verrät: den "
            "Text in das größte Rechteck innerhalb der Blase zu passen "
            "trifft die Größe, die ein Letterer gewählt hat — an 246 "
            "fertigen Blasen gemessen —, während ein einfaches Rechteck "
            "um eine Blase herum nichts darüber verrät. Jede Karte sagt "
            "jetzt außerdem, in welcher Größe sie einfügen würde; das "
            "war die Frage, die die Karten nie beantwortet haben.",
        ],
    }),
    ("1.22.7", {
        "en": [
            "Ctrl+Alt+C opens the text colour dialog. Choosing a colour "
            "is two clicks into a panel otherwise, and it is wanted in "
            "the middle of a page rather than at the start of one. "
            "Krita's own Ctrl+Alt+C (canvas size) loses the key while "
            "the docker is up, and like every TypeR key it can be "
            "rebound in Setup.",
            "A font you find in the search window can be kept where you "
            "found it: right-click it and it goes into the Fonts tab's "
            "favourites. Until now the only thing you could do with a "
            "font you had just found was use it once - starring it "
            "meant leaving and finding it a second time. The window has "
            "the real Fonts panel on loan rather than a copy, so the "
            "starred list behind the tab bar is right the moment the "
            "menu closes.",
            "A brand-new installation is now told that TypeR listens "
            "for keys at all. One short window at the first start, "
            "Ctrl+Space as the example, and a button that goes straight "
            "to the full list in Setup - which is also the answer to "
            "how you make your own. Ctrl+Space because it is the only "
            "key that already works on a fresh install: the outline "
            "keys want a text layer and the preset keys want presets "
            "that do not exist yet.",
            "That window waits for a document and for a moment when "
            "nothing else wants answering, so it does not arrive on top "
            "of a dialog or while Krita is in the background - and it "
            "never comes twice. Nobody who already has TypeR is "
            "greeted, which would make it the one thing in the plugin "
            "nobody can check, so writing the word again into its "
            "setting asks for it once more.",
        ],
        "de": [
            "Strg+Alt+C öffnet den Textfarben-Dialog. Eine Farbe zu "
            "wählen sind sonst zwei Klicks in ein Panel hinein, und "
            "gebraucht wird sie mitten auf einer Seite, nicht am "
            "Anfang. Kritas eigenes Strg+Alt+C (Leinwandgröße) verliert "
            "die Taste, solange der Docker offen ist; wie jede "
            "TypeR-Taste ist sie in Setup umbelegbar.",
            "Eine Schrift, die du im Suchfenster findest, kannst du "
            "dort behalten, wo du sie gefunden hast: Rechtsklick, und "
            "sie wandert in die Favoriten des Fonts-Tabs. Bisher konnte "
            "man mit einer gerade gefundenen Schrift nur eines tun — "
            "sie einmal benutzen; für den Stern musste man das Fenster "
            "verlassen und sie ein zweites Mal suchen. Das Fenster hat "
            "den echten Fonts-Tab geliehen, keine Kopie, also stimmt "
            "die Liste hinter der Reiterleiste in dem Moment, in dem "
            "das Menü zugeht.",
            "Eine frisch installierte TypeR sagt jetzt überhaupt "
            "erstmal, dass sie auf Tasten hört. Ein kurzes Fenster beim "
            "ersten Start, Strg+Leertaste als Beispiel und ein Knopf "
            "direkt zur vollständigen Liste in Setup — die zugleich die "
            "Antwort darauf ist, wie man eigene vergibt. "
            "Strg+Leertaste, weil es die einzige Taste ist, die auf "
            "einer frischen Installation schon stimmt: die Konturtasten "
            "brauchen eine Textebene, die Preset-Tasten brauchen "
            "Presets, die es noch nicht gibt.",
            "Dieses Fenster wartet auf ein Dokument und auf einen "
            "Moment, in dem nichts anderes beantwortet werden will — es "
            "landet also nicht auf einem Dialog und nicht, während "
            "Krita im Hintergrund steht —, und es kommt kein zweites "
            "Mal. Wer TypeR schon hat, wird nie begrüßt, womit es das "
            "einzige wäre, das niemand prüfen kann: das Wort again in "
            "seine Einstellung geschrieben holt es noch einmal.",
        ],
    }),
    ("1.22.6", {
        "en": [
            "Six keys for the outlines, because switching one on and "
            "nudging its width is something you do over and over on one "
            "page and it meant opening a dialog every time. Ctrl+Alt+O "
            "turns the outline on and off, Ctrl+Alt+Up/Down makes it "
            "wider or narrower, and the same with Shift held does the "
            "second outline. All six are rebindable in Setup. The "
            "second outline has no switch of its own - 0 px is what off "
            "means there - so its toggle remembers the width it is "
            "switching away from and puts that back.",
            "The font window (Ctrl+Space) has three tabs now. Search is "
            "the list it always was. Fonts is the Fonts tab itself, "
            "lent to the window while it is open, so the fonts you "
            "starred and sorted into categories are a click away "
            "instead of a window away. Presets is new: pick a manga, "
            "pick a character, and there are the fonts they talk in, "
            "each with the preset it was saved in. That answers \u201cI "
            "want the font this character uses\u201d, which a list of "
            "family names cannot. A manga whose presets were saved "
            "without characters skips that middle column.",
            "Resting on one of those presets shows its hotkey, so the "
            "window also answers how to reach it without the mouse.",
            "The hotkey list in Setup has a search over it. It matches "
            "the key, what it does and which manga it belongs to all at "
            "once, and the key in both spellings - the stored "
            "Ctrl+Alt+O and the Strg+Alt+O you see. It says \u201c3 of "
            "97 keys match\u201d while you type, or that nothing is "
            "bound to it and the key is free, which is the question you "
            "were asking.",
            "Fixed: the confirmation added to deleting a preset went "
            "through a message box the automated tests could not "
            "answer, and they had been stopping at that point ever "
            "since without saying so. Every confirmation in the docker "
            "goes through one place now, which a test can answer - and "
            "what each answer does is tested both ways.",
        ],
        "de": [
            "Sechs Tasten für die Konturen, weil eine anzuschalten und "
            "in der Breite nachzuziehen etwas ist, das man auf einer "
            "Seite immer wieder tut — und dafür jedes Mal ein Fenster "
            "aufgehen musste. Strg+Alt+O schaltet die Kontur an und "
            "aus, Strg+Alt+Hoch/Runter macht sie breiter oder schmaler, "
            "dasselbe mit Umschalt gilt der zweiten Kontur. Alle sechs "
            "sind in Setup umbelegbar. Die zweite Kontur hat keinen "
            "eigenen Schalter — dort heißt 0 px aus —, deshalb merkt "
            "sich ihr Umschalter die Breite, von der er wegschaltet, "
            "und legt sie zurück.",
            "Das Schriftfenster (Strg+Leertaste) hat jetzt drei Reiter. "
            "Suche ist die Liste, die es immer war. Schriften ist der "
            "Fonts-Tab selbst, dem Fenster geliehen, solange es offen "
            "ist — die Schriften, die du mit Stern und Kategorien "
            "sortiert hast, sind also einen Klick entfernt statt ein "
            "Fenster. Presets ist neu: Manga auswählen, Charakter "
            "auswählen, und da stehen die Schriften, in denen er "
            "spricht, jede mit dem Preset, in dem sie gespeichert "
            "wurde. Das beantwortet „ich will die Schrift, die dieser "
            "Charakter benutzt“ — was eine Liste von Schriftnamen nicht "
            "kann. Bei einem Manga, dessen Presets ohne Charaktere "
            "gespeichert sind, fällt die mittlere Spalte weg.",
            "Wer auf so einem Preset verweilt, sieht dessen Hotkey — "
            "das Fenster sagt also auch, wie man ohne Maus dorthin "
            "kommt.",
            "Über der Hotkey-Liste in Setup steht eine Suche. Sie "
            "trifft Taste, Bedeutung und Manga gleichzeitig, und die "
            "Taste in beiden Schreibweisen — dem gespeicherten "
            "Ctrl+Alt+O und dem Strg+Alt+O, das du siehst. Während du "
            "tippst steht darunter „3 von 97 Tasten passen“ oder eben, "
            "dass nichts darauf liegt und die Taste frei ist — also "
            "genau die Frage, die man gestellt hat.",
            "Behoben: die Rückfrage vor dem Löschen eines Presets lief "
            "über ein Meldungsfenster, das die automatischen Tests "
            "nicht beantworten konnten — und sie blieben seitdem an "
            "dieser Stelle stehen, ohne es zu sagen. Jede Rückfrage im "
            "Docker geht jetzt durch eine einzige Stelle, die ein Test "
            "beantworten kann, und was jede Antwort bewirkt, ist in "
            "beide Richtungen geprüft.",
        ],
    }),
    ("1.22.5", {
        "en": [
            "TextShapR recommends a better shape, and this time it was "
            "measured rather than judged by eye. 1238 lettered blocks "
            "out of eleven finished chapters were handed back to the "
            "shaper, and the question asked of each was: where does the "
            "arrangement the letterer actually chose come out in the "
            "ranking? First for 36.1 % of them before this version, "
            "45.9 % after; in the top three for 81.3 % before and 86.6 "
            "% after.",
            "The one thing those pages said that no amount of looking "
            "at bubbles would have: the shaper wanted one line too few. "
            "Of the blocks where it disagreed, 86 % were an argument "
            "about the number of lines rather than where to break them, "
            "and nearly always it had picked exactly one line fewer. "
            "Geometry says how many lines of this height a bubble's "
            "proportions imply; a letterer also breaks for sense, and "
            "that almost always means more, shorter lines. The ideal "
            "leans half a line that way now.",
            "Fixed: where nothing on offer could fill the selection - a "
            "whole panel selected with the size left where it sits for "
            "speech bubbles - it recommended two long lines lost in the "
            "middle of it. Four of the judgements stop telling "
            "candidates apart at once in that case, and what was left "
            "paid a two-line stack for an absence, since two lines are "
            "trivially even and have no step between them to be ragged. "
            "A judgement with nothing to judge is no longer worth full "
            "marks, the line-count charge keeps its order past the "
            "point where it used to stop, and the shape of the block "
            "takes the weight the fill cannot use. None of it can touch "
            "a bubble the text does fill.",
            "The size is still the real answer for a selection that "
            "big: at 52 px nothing fills a whole panel, and the shaper "
            "is only picking the best of a bad set.",
        ],
        "de": [
            "TextShapR schlägt eine bessere Form vor — und diesmal ist "
            "das gemessen und nicht nach Augenmaß beurteilt. 1238 "
            "gesetzte Textblöcke aus elf fertigen Kapiteln sind an den "
            "Shaper zurückgegeben worden, mit der Frage: auf welchem "
            "Platz landet die Anordnung, die der Letterer tatsächlich "
            "gewählt hat? Vor dieser Version bei 36,1 % auf Platz eins, "
            "danach bei 45,9 %; unter den ersten drei vorher 81,3 %, "
            "danach 86,6 %.",
            "Das eine, was diese Seiten verraten haben und kein Blick "
            "auf Sprechblasen: dem Shaper fehlte eine Zeile. Von den "
            "Blöcken, bei denen er widersprach, ging es in 86 % um die "
            "*Anzahl* der Zeilen und nicht darum, wo umgebrochen wird — "
            "und fast immer hatte er genau eine Zeile weniger gewählt. "
            "Die Geometrie sagt, wie viele Zeilen dieser Höhe die "
            "Proportionen einer Blase verlangen; ein Letterer bricht "
            "aber auch nach Sinn um, und das heißt fast immer mehr und "
            "kürzere Zeilen. Das Ideal neigt sich jetzt um eine halbe "
            "Zeile in diese Richtung.",
            "Behoben: wo nichts die Auswahl füllen konnte — ein ganzes "
            "Panel markiert, die Größe aber auf dem Wert für "
            "Sprechblasen — empfahl er zwei lange Zeilen, verloren in "
            "der Mitte. Vier der Bewertungen hören in dem Fall "
            "gleichzeitig auf zu unterscheiden, und was übrig blieb, "
            "bezahlte einen Zweizeiler für eine Abwesenheit: zwei "
            "Zeilen sind trivial ausgewogen und haben keinen "
            "Zeilensprung, der ungleichmäßig sein könnte. Eine "
            "Bewertung ohne Beweislage bekommt keine Bestnote mehr, die "
            "Zeilenzahl-Strafe behält ihre Reihenfolge über den Punkt "
            "hinaus, an dem sie früher stehenblieb, und die Form des "
            "Blocks übernimmt das Gewicht, das die Füllung nicht nutzen "
            "kann. Nichts davon kann eine Blase anfassen, die der Text "
            "füllt.",
            "Die Größe bleibt trotzdem die eigentliche Antwort bei so "
            "einer Auswahl: bei 52 px füllt nichts ein ganzes Panel, "
            "und der Shaper wählt nur das Beste aus einem schlechten "
            "Satz.",
        ],
    }),
    ("1.22.4", {
        "en": [
            "Nothing is deleted for good any more. Deleting a preset "
            "used to be one click with no question and no way back. It "
            "asks now - and whatever leaves the preset list is kept "
            "under “Setup → Recently deleted” with its manga, its "
            "character and the time it went, to be put back with one "
            "click. That holds for an import that overwrote a group or "
            "a reset just as much as for the delete button, because "
            "what is kept is whatever the list lost, however it lost "
            "it.",
            "Liquify follows the hand now. A cap stopped a point once "
            "it had moved 1.6 brush widths, so a stroke went dead a "
            "third of the way in - dragging five times as far and ten "
            "times as far gave the same picture - and using a wider "
            "brush elsewhere on the same letter silently rewrote the "
            "warp already there. The cap is gone.",
            "The force slider reads true. The dab sat at the end of its "
            "step, so the material was always behind the middle of the "
            "brush where the brush has least grip; at low force it fell "
            "out of the brush altogether. Measured as the share of the "
            "drag the material takes, the slider gave 2 / 6 / 17 / 41 / "
            "100 % at 10 / 25 / 50 / 75 / 100. It now gives 14 / 25 / "
            "47 / 82 / 100, and at full force the material goes exactly "
            "where the hand goes.",
            "A wide brush no longer shreds the letter. How finely the "
            "outline was walked came from the brush, so the widest "
            "brush - the one you reach for to make a soft bend - gave "
            "the coarsest outline and collapsed thin strokes into "
            "hairlines. It comes from the letter now. The ring under "
            "the pointer was also drawn a quarter too big; it is the "
            "size that really works. And Expand, Pinch and the twirls "
            "go on working while the hand is still, which they were "
            "always supposed to do.",
            "Fixed: pointing at a letter that another letter had been "
            "dragged across picked the wrong one. The letter was chosen "
            "by a square around its middle, so the box of the letter on "
            "top reached over its neighbour's ink - and the brush then "
            "said “nothing under the brush there” over ink you could "
            "plainly see, or quietly deformed the letter you were not "
            "pointing at. The ink decides now.",
        ],
        "de": [
            "Nichts wird mehr endgültig gelöscht. Ein Preset zu löschen "
            "war ein Klick ohne Nachfrage und ohne Weg zurück. Jetzt "
            "wird gefragt — und was aus der Preset-Liste verschwindet, "
            "liegt unter „Setup → Kürzlich gelöscht“ mit Manga, "
            "Charakter und Zeitpunkt und lässt sich mit einem Klick "
            "zurücklegen. Das gilt für einen Import, der eine Gruppe "
            "überschrieben hat, genauso wie für den Löschen-Knopf: "
            "aufgehoben wird, was die Liste verloren hat, egal wodurch.",
            "Verflüssigen folgt jetzt der Hand. Eine Grenze stoppte "
            "einen Punkt, sobald er 1,6 Pinselbreiten gewandert war — "
            "ein Strich war nach einem Drittel tot, fünfmal und zehnmal "
            "so weit ziehen ergab dasselbe Bild — und ein breiterer "
            "Pinsel anderswo am selben Buchstaben schrieb die "
            "bestehende Verformung stillschweigend um. Die Grenze ist "
            "weg.",
            "Der Kraftregler liest sich richtig. Der Pinselabdruck saß "
            "am Ende seines Schritts, das Material also immer hinter "
            "der Pinselmitte, wo der Pinsel am wenigsten greift; bei "
            "kleiner Kraft fiel es ganz aus dem Pinsel. Gemessen am "
            "Anteil des Zugwegs gab der Regler 2 / 6 / 17 / 41 / 100 % "
            "bei 10 / 25 / 50 / 75 / 100. Jetzt gibt er 14 / 25 / 47 / "
            "82 / 100, und bei voller Kraft geht das Material exakt "
            "dahin, wo die Hand hingeht.",
            "Ein breiter Pinsel zerfetzt den Buchstaben nicht mehr. Wie "
            "fein die Kontur abgelaufen wurde, kam vom Pinsel — der "
            "breiteste Pinsel, den man für eine weiche Biegung nimmt, "
            "gab also die gröbste Kontur und ließ dünne Striche zu "
            "Haarlinien zusammenfallen. Das kommt jetzt vom Buchstaben. "
            "Der Ring unter dem Zeiger war außerdem ein Viertel zu groß "
            "gezeichnet; er hat jetzt die Größe, die wirklich wirkt. "
            "Und Aufblasen, Einziehen und die Wirbel arbeiten weiter, "
            "während die Hand stillsteht — wie vorgesehen.",
            "Behoben: auf einen Buchstaben zu zeigen, über den ein "
            "anderer gezogen wurde, traf den falschen. Der Buchstabe "
            "wurde über ein Quadrat um seine Mitte gesucht, das "
            "Kästchen des oberen griff also über die Tinte des Nachbarn "
            "— und der Pinsel meldete dann „nichts unter dem Pinsel“ "
            "über deutlich sichtbarer Tinte oder verformte "
            "stillschweigend den Buchstaben, auf den du nicht gezeigt "
            "hast. Jetzt entscheidet die Tinte.",
        ],
    }),
    ("1.22.3", {
        "en": [
            "The Giongo tab is laid out the way the web tool it is "
            "modelled on is laid out. The canvas has a column of its "
            "own, with the tool in hand and the letter size above it "
            "and that tool’s own settings, the actions and the legend "
            "under it. The settings are nine named panes in two columns "
            "- Text, Letter style, Layout, Favourites, Intensity, Fill, "
            "Outline, Shadow & motion, Save, Gacha - with every type on "
            "a strip across the top of them, the one that best suits "
            "what you typed starred. A slider is now a short name over "
            "a rail, three side by side, which is why all of that fits "
            "in a window at once.",
            "Liquify and Points no longer have a section each in the "
            "settings: the tool is the switch, and the brush sits under "
            "the canvas while the brush is in hand. A gacha roll fills "
            "the canvas instead of six thumbnails in a corner, and says "
            "how to get back.",
            "The sound dictionary opens under the text field rather "
            "than in a window over the panel, grouped and scrolling, "
            "and it has grown from 65 sounds to 156 - explosions, "
            "dread, shock and silence, water, eating, everyday small "
            "sounds, and a Latin half, because a scanlation sets BOOM "
            "and not ドーン. ▦ beside a group draws the whole group in the "
            "look you have now and saves it as one sheet.",
            "New: favourites. Save a look under a name and drop it onto "
            "the next sound - the words and whatever you did to that "
            "one shape stay where they are. New: a switch for the "
            "handles, so the ring and the arrows are out of the way "
            "while you look at the result. New: the settings to and "
            "from the clipboard as text, which is what a docker can "
            "offer instead of a share link.",
        ],
        "de": [
            "Der Giongo-Tab ist so angeordnet wie das Web-Werkzeug, "
            "nach dem er gebaut ist. Die Leinwand hat eine eigene "
            "Spalte, mit dem Werkzeug in der Hand und der "
            "Buchstabengröße darüber und den Einstellungen dieses "
            "Werkzeugs, den Aktionen und der Legende darunter. Die "
            "Einstellungen sind neun benannte Bereiche in zwei Spalten "
            "- Text, Schriftbild, Anordnung, Favoriten, Stärke, "
            "Füllung, Kontur, Schatten & Bewegung, Speichern, Gacha - "
            "mit allen Arten auf einem Streifen darüber, die am besten "
            "passende mit Stern. Ein Regler ist jetzt ein kurzer Name "
            "über einer Schiene, drei nebeneinander; deshalb passt das "
            "alles auf einmal in ein Fenster.",
            "Verflüssigen und Punkte haben keine eigenen Abschnitte "
            "mehr: das Werkzeug ist der Schalter, und der Pinsel sitzt "
            "unter der Leinwand, solange der Pinsel in der Hand ist. "
            "Ein Gacha-Wurf füllt die Leinwand statt sechs Briefmarken "
            "in einer Ecke und sagt, wie man zurückkommt.",
            "Das Laut-Verzeichnis öffnet sich unter dem Textfeld statt "
            "in einem Fenster über dem Panel, gruppiert und scrollend, "
            "und ist von 65 auf 156 Laute gewachsen - Explosionen, "
            "Grauen, Schock und Stille, Wasser, Essen, Alltagsgeräusche "
            "und eine lateinische Hälfte, denn eine Scanlation setzt "
            "BOOM und nicht ドーン. ▦ neben einer Gruppe zeichnet die "
            "ganze Gruppe im aktuellen Look und speichert sie als ein "
            "Blatt.",
            "Neu: Favoriten. Einen Look unter einem Namen speichern und "
            "auf den nächsten Laut werfen - die Worte und alles, was du "
            "an dieser einen Form gemacht hast, bleiben. Neu: ein "
            "Schalter für die Griffe, damit Ring und Pfeile beim "
            "Anschauen nicht im Weg sind. Neu: die Einstellungen als "
            "Text in die Zwischenablage und zurück - das ist, was ein "
            "Docker statt eines Share-Links anbieten kann.",
        ],
    }),
    ("1.22.2", {
        "en": [
            "“Report a problem…” now brings the errors with it. The "
            "places that used to swallow one write it down instead - a "
            "preview that could not be drawn, an insert that failed, a "
            "file that would not save - and so does every error the "
            "plugin shows you in its status line. Anything nobody "
            "caught at all is caught once, too. The last dozen are "
            "kept, each with the last few lines of its traceback, and "
            "they go into the report under “What the plugin noticed”. "
            "Still nothing is sent on its own.",
            "Fixed: the handler that watches the tab bar for dropped "
            "panels could be asked to work after the docker it belongs "
            "to was already gone, and raised instead of quietly giving "
            "up. It only showed up once the report started catching "
            "what nobody caught.",
        ],
        "de": [
            "„Problem melden…“ bringt jetzt die Fehler mit. Die "
            "Stellen, die bisher einen verschluckt haben, schreiben ihn "
            "auf - eine Vorschau, die nicht gezeichnet werden konnte, "
            "ein fehlgeschlagenes Einfügen, eine Datei, die sich nicht "
            "speichern ließ - und ebenso jeder Fehler, den das Plugin "
            "dir in der Statuszeile zeigt. Was niemand gefangen hat, "
            "wird einmal zentral gefangen. Die letzten zwölf bleiben "
            "erhalten, je mit den letzten Zeilen ihres Tracebacks, und "
            "stehen im Bericht unter „What the plugin noticed“. Von "
            "allein wird weiterhin nichts gesendet.",
            "Behoben: der Handler, der die Tab-Leiste auf abgelegte "
            "Panels beobachtet, konnte noch arbeiten sollen, nachdem "
            "der Docker, zu dem er gehört, schon weg war - und warf "
            "einen Fehler, statt stillschweigend aufzugeben. "
            "Aufgefallen ist das erst, als der Bericht anfing, "
            "Ungefangenes zu fangen.",
        ],
    }),
    ("1.22.1", {
        "en": [
            "A patch release: what a couple of recordings turned up, "
            "and a way to tell me about the next one.",
            "“Halftone” drew a *gradient* - dots growing from nothing "
            "at the top of the word to solid at the bottom - so the "
            "upper half of every letter dissolved into its white "
            "outline and the lettering read as a white blob. There are "
            "two fills now, as in the tool this rebuilds: “Halftone” is "
            "flat, “Halftone gradient” is the shaded one. (The SVG "
            "export had been writing the flat one all along, so the "
            "preview and the saved file did not even agree.)",
            "The tool in hand was all but invisible: a checked button "
            "in a dark theme looks like an unchecked one, so a drag "
            "with the eraser looked like a drag with the brush doing "
            "nothing. The tool in hand is marked now, and a drag that "
            "touches no letter says so instead of doing nothing in "
            "silence.",
            "A letter opened for point editing keeps its own outline "
            "and no longer follows the font - which is the point of "
            "opening it, but it happened silently. The count of letters "
            "with their own outline is shown under the canvas whatever "
            "tool is in hand, and changing the font says it.",
            "With Power, Roughness or Momentum turned up, everything "
            "the mouse pointed at sat a little beside the letter it was "
            "drawn as: the panel laid the letters out from the settings "
            "as typed, the renderer from the settings with the macros "
            "applied.",
            "Closing the popped-out window could take Krita down with "
            "it (QScrollArea::takeWidget in the close event, twice in "
            "the crash log). The window never takes the panel out of "
            "its scroll area now.",
            "New: “Report a problem…” beside the version in Setup. It "
            "gathers the version, Krita, Qt, the system and the "
            "settings in play, shows you the lot, and lets you copy it, "
            "save it, or open a prefilled issue. Nothing is sent on its "
            "own, and nothing is collected that you are not shown.",
        ],
        "de": [
            "Ein Patch-Release: was zwei Aufnahmen zutage gebracht "
            "haben, und ein Weg, mir das nächste Mal Bescheid zu sagen.",
            "„Raster“ zeichnete einen *Verlauf* - Punkte, die von "
            "nichts oben bis voll unten wachsen - also löste sich die "
            "obere Hälfte jedes Buchstabens in seiner weißen Kontur auf "
            "und das Lettering las sich als weißer Klumpen. Jetzt gibt "
            "es zwei Füllungen, wie im Vorbild: „Raster“ ist flach, "
            "„Rasterverlauf“ ist der schattierte. (Der SVG-Export "
            "schrieb ohnehin schon immer das flache - Vorschau und "
            "Datei waren also nie gleich.)",
            "Welches Werkzeug an war, sah man kaum: ein gedrückter "
            "Knopf im dunklen Thema sieht aus wie ein nicht gedrückter, "
            "also wirkte ein Zug mit dem Radierer wie ein Pinselzug, "
            "der nichts tut. Das aktive Werkzeug ist jetzt markiert, "
            "und ein Zug, der keinen Buchstaben trifft, sagt es, statt "
            "stumm nichts zu tun.",
            "Ein für die Punkte geöffneter Buchstabe behält seine "
            "eigene Kontur und folgt der Schrift nicht mehr - genau "
            "dafür ist das Öffnen da, aber es geschah stillschweigend. "
            "Die Zahl der Buchstaben mit eigener Kontur steht jetzt "
            "unter der Leinwand, bei jedem Werkzeug, und ein "
            "Schriftwechsel sagt es.",
            "Mit aufgedrehter Wucht, Rauheit oder Schwung zeigte alles, "
            "worauf die Maus zielte, ein Stück neben den gezeichneten "
            "Buchstaben: das Panel setzte die Buchstaben aus den "
            "getippten Werten, der Renderer aus denen mit den Makros "
            "darauf.",
            "Das Schließen des herausgezogenen Fensters konnte Krita "
            "mitreißen (QScrollArea::takeWidget im Close-Event, zweimal "
            "im Absturzprotokoll). Das Fenster nimmt das Panel nicht "
            "mehr aus seinem Scrollbereich.",
            "Neu: „Problem melden…“ neben der Version im Setup-Tab. "
            "Sammelt Version, Krita, Qt, System und die gerade "
            "eingestellten Werte, zeigt dir alles, und du kannst es "
            "kopieren, speichern oder ein vorausgefülltes Issue öffnen. "
            "Von allein wird nichts gesendet, und nichts gesammelt, was "
            "du nicht siehst.",
        ],
    }),
    ("1.22", {
        "en": [
            "The Giongo tab (drawn sound effects) grew a lot this time, "
            "and it is “use it and tell me what breaks” rather than "
            "finished. Expect rough edges, especially in Liquify: the "
            "brush does what it says, but it is blunt - a firm stroke "
            "smears a word rather than nudging it, and it has no "
            "pressure, no smoothing and no undo while the mouse is down. "
            "Everything here can be undone (Ctrl+Z), and nothing touches "
            "your page until you insert it.",
            "The letters can be drawn on now. Four tools sit over the "
            "preview: move a letter, push it about with a brush "
            "(Liquify), take hold of the outline’s own points, or wipe "
            "parts of it away. A letter you have edited still follows the "
            "layout, the path and the per-letter moves, and one undo "
            "takes a whole stroke back.",
            "Your own lettering can be the letter style. Point the import "
            "at images, a folder or a ZIP — each file is the letter its "
            "name is (ド.png is ド) — and they are traced into outlines "
            "once and then drawn like any other letter, fill, outlines "
            "and all.",
            "A dictionary of 65 known sound effects to pick from instead "
            "of typing: kana, reading and what it means, searchable in "
            "German and English, and picking one sets the look that suits "
            "it.",
            "New in the look: a caption beside the effect (a small “BOOM” "
            "under a drawn ドカーン), a dakuten button for ア゙ and ン゙, "
            "negative lettering, line-only and line-in-halftone fills, "
            "noise lines in three hands, and decorations — impact rays, "
            "debris, sparkle, drops.",
            "Undo and redo in the panel, on Ctrl+Z and Ctrl+Y, with every "
            "change a step — and while you are typing in the text field "
            "the keys belong to the field.",
            "Saving: every layer as its own PNG in one ZIP (all on the "
            "same canvas, so they stack again), a PSD written by Krita "
            "itself, and a size of 1× to 4× for PNG and ZIP. Font files "
            "that are not installed can be loaded by hand, and there is a "
            "font list that shows each font in itself.",
            "The tab is much faster. One frame with thicken and two "
            "outlines cost 1352 ms and now costs 33; dragging a letter "
            "cost 23 ms a step and now costs 2. Thicken and outline are "
            "the same operation twice, and a letter’s shape does not "
            "depend on where it sits — both were being recomputed from "
            "nothing, sixty times a second.",
            "Pulled out into its own window, the tab now has the "
            "lettering filling the left and the settings beside it. The "
            "window also fits on the screen again: it used to be taller "
            "than 1080 px and could not be made shorter, so it sat with "
            "its bottom edge under the desktop.",
        ],
        "de": [
            "Der Giongo-Tab (gezeichnete Soundeffekte) hat diesmal viel "
            "dazubekommen, und er ist eher „benutz ihn und sag mir, was "
            "kaputtgeht“ als fertig. Rechne mit rauen Kanten, vor allem "
            "bei Verflüssigen: der Pinsel tut, was draufsteht, ist aber "
            "grob — ein fester Strich verschmiert ein Wort, statt es "
            "anzuschubsen, und es gibt weder Druck noch Glättung noch ein "
            "Undo während die Maus unten ist. Alles hier lässt sich "
            "zurücknehmen (Strg+Z), und nichts fasst deine Seite an, "
            "bevor du es einfügst.",
            "Man kann die Buchstaben jetzt bearbeiten. Über der Vorschau "
            "liegen vier Werkzeuge: Buchstaben bewegen, ihn mit einem "
            "Pinsel herumschieben (Verflüssigen), die Punkte der Kontur "
            "selbst anfassen oder Teile wegwischen. Ein bearbeiteter "
            "Buchstabe folgt weiter dem Layout, dem Pfad und den "
            "Einzelbuchstaben-Edits, und ein Undo nimmt einen ganzen "
            "Strich zurück.",
            "Eigene Letterings können der Buchstabenstil sein. Der Import "
            "nimmt Bilder, einen Ordner oder ein ZIP — jede Datei ist der "
            "Buchstabe, nach dem sie heißt (ド.png ist ド) — zeichnet sie "
            "einmal nach und setzt sie danach wie jeden anderen "
            "Buchstaben, mit Füllung, Konturen und allem.",
            "Ein Wörterbuch mit 65 bekannten Lauteffekten zum Auswählen "
            "statt Tippen: Kana, Lesung und Bedeutung, durchsuchbar auf "
            "Deutsch und Englisch, und mit dem Laut kommt gleich der "
            "passende Look.",
            "Neu im Aussehen: eine Beischrift neben dem Effekt (ein "
            "kleines „BOOM“ unter einem gezeichneten ドカーン), ein "
            "Dakuten-Knopf für ア゙ und ン゙, Negativ-Lettering, die "
            "Füllungen „nur Linie“ und „Linie im Raster“, Rauschlinien in "
            "drei Händen und Deko — Aufprallstrahlen, Trümmer, Funkeln, "
            "Tropfen.",
            "Undo und Redo im Panel, auf Strg+Z und Strg+Y, und jede "
            "Änderung ist ein Schritt — während du im Textfeld tippst, "
            "gehören die Tasten dem Textfeld.",
            "Speichern: jede Ebene als eigenes PNG in einem ZIP (alle auf "
            "derselben Fläche, also wieder stapelbar), ein PSD, das Krita "
            "selbst schreibt, und eine Größe von 1× bis 4× für PNG und "
            "ZIP. Nicht installierte Schriftdateien lassen sich von Hand "
            "laden, und es gibt eine Schriftliste, die jede Schrift in "
            "sich selbst zeigt.",
            "Der Tab ist deutlich schneller. Ein Bild mit Verdicken und "
            "zwei Konturen kostete 1352 ms und kostet jetzt 33; einen "
            "Buchstaben zu ziehen kostete 23 ms pro Schritt und kostet "
            "jetzt 2. Verdicken und Kontur sind dieselbe Rechnung "
            "zweimal, und die Form eines Buchstabens hängt nicht davon "
            "ab, wo er steht — beides wurde sechzigmal pro Sekunde neu "
            "ausgerechnet.",
            "Im eigenen Fenster füllt das Lettering jetzt die linke Seite "
            "und die Einstellungen stehen daneben. Das Fenster passt auch "
            "wieder auf den Bildschirm: es war höher als 1080 px und ließ "
            "sich nicht kleiner machen, saß also mit der Unterkante unter "
            "dem Desktop.",
        ],
    }),
    ("1.21", {
        "en": [
            "The script is something you write now, not only something "
            "you load. \u201c+ New\u201d starts an empty one, a line can be "
            "edited where it is read \u2014 in the table with F2 or the "
            "right click, or in the field above the preview \u2014 and "
            "lines can be inserted, deleted and moved. A page break can be "
            "set by hand where the script forgot one; the automatic "
            "\u201cPage 12\u201d detection is untouched and still does the "
            "work. A corrected line now goes back into the script text as "
            "well, so Analyze no longer quietly undoes it.",
            "The Batch tab holds the script itself. Every line is there, "
            "ticked and already paired with a bubble \u2014 untick what "
            "should not be placed instead of filling in what should. You "
            "can type straight into a line, and Enter writes the next one; "
            "page bars show where a page begins; a picker switches between "
            "the open scripts without leaving the tab.",
            "Text now fits the real outline of the bubble. \u201cRound\u201d "
            "used to inscribe an ellipse in the box around your selection, "
            "which spills out of anything that is not an oval \u2014 a "
            "cloud, a shout, a bubble with a tail. The selection mask is "
            "the shape, so each line is limited by the narrowest part it "
            "crosses and centred where it actually sits. A rectangular "
            "marquee has no shape to follow and keeps the old behaviour.",
            "Ctrl+Space anywhere in Krita opens a font search: type a few "
            "letters and the font is on the text, favourites first, each "
            "row drawn in its own font. The preview can be switched off.",
            "Setup lists every hotkey, TypeR\u2019s own and the preset keys "
            "you bound yourself, with the character, the preset and the "
            "manga each belongs to \u2014 and TypeR\u2019s own keys can be "
            "rebound there. A combination a preset already owns is refused "
            "rather than quietly taken.",
            "Setup has a Credits section: for every feature, whose idea it "
            "was and who wrote it. A good part of this plugin rebuilds "
            "somebody else\u2019s idea, and now it says so.",
            "The font properties window finds the other versions of a "
            "font. Windows lists \u201cAnime Ace\u201d, \u201cAnime Ace 2.0 "
            "BB\u201d and \u201cAnime Ace 3 BB\u201d as three unrelated "
            "families; they are shown together now, under their own "
            "heading, with the cuts of the open one above them.",
        ],
        "de": [
            "Das Skript ist jetzt etwas, das du schreibst, nicht nur etwas, "
            "das du l\u00e4dst. \u201e+ Neu\u201c f\u00e4ngt ein leeres an, eine "
            "Zeile l\u00e4sst sich dort \u00e4ndern, wo man sie liest \u2014 in "
            "der Tabelle mit F2 oder Rechtsklick, oder im Feld \u00fcber der "
            "Vorschau \u2014 und Zeilen lassen sich einf\u00fcgen, l\u00f6schen "
            "und verschieben. Einen Seitenwechsel kannst du von Hand "
            "setzen, wo das Skript keinen hat; die automatische "
            "\u201ePage 12\u201c-Erkennung bleibt unangetastet und macht "
            "weiter die Arbeit. Eine korrigierte Zeile geht jetzt auch in "
            "den Skripttext zur\u00fcck \u2014 Analysieren macht sie nicht "
            "mehr still r\u00fcckg\u00e4ngig.",
            "Der Stapel-Reiter hat das Skript selbst drin. Jede Zeile steht "
            "da, angehakt und schon einer Blase zugeordnet \u2014 du hakst "
            "ab, was nicht gesetzt werden soll, statt einzutragen, was "
            "gesetzt werden soll. Du kannst direkt in eine Zeile tippen, "
            "und Enter legt die n\u00e4chste an; Seitenbalken zeigen, wo "
            "eine Seite beginnt; eine Auswahl wechselt das Skript, ohne "
            "den Reiter zu verlassen.",
            "Text passt sich jetzt der echten Blasenkontur an. \u201eRund\u201c "
            "hat bisher eine Ellipse in den Kasten um deine Auswahl "
            "gelegt, und die steht bei allem \u00fcber, was kein Oval ist "
            "\u2014 Wolke, Schrei, Blase mit Tail. Die Auswahlmaske ist die "
            "Form: jede Zeile wird von der schmalsten Stelle begrenzt, die "
            "sie durchquert, und sitzt dort zentriert, wo sie wirklich "
            "liegt. Eine rechteckige Auswahl hat keine Form zum Folgen und "
            "beh\u00e4lt das bisherige Verhalten.",
            "Strg+Leertaste \u00f6ffnet \u00fcberall in Krita eine "
            "Schriftsuche: ein paar Buchstaben tippen und die Schrift "
            "sitzt, Favoriten zuerst, jede Zeile in ihrer eigenen Schrift "
            "gezeichnet. Die Vorschau l\u00e4sst sich abschalten.",
            "Die Einstellungen listen jedes Tastenk\u00fcrzel auf \u2014 die "
            "von TypeR und die Preset-Tasten, die du selbst belegt hast, "
            "mit Charakter, Preset und Manga. Die TypeR-eigenen Tasten "
            "lassen sich dort umbelegen. Eine Kombination, die schon einem "
            "Preset geh\u00f6rt, wird abgelehnt statt still \u00fcbernommen.",
            "Die Einstellungen haben einen Credits-Abschnitt: zu jeder "
            "Funktion, von wem die Idee kam und wer sie geschrieben hat. "
            "Ein guter Teil dieses Plugins baut die Idee von jemand "
            "anderem nach, und jetzt steht es da.",
            "Das Schrift-Eigenschaftenfenster findet die anderen Versionen "
            "einer Schrift. Windows f\u00fchrt \u201eAnime Ace\u201c, "
            "\u201eAnime Ace 2.0 BB\u201c und \u201eAnime Ace 3 BB\u201c als "
            "drei Familien ohne Zusammenhang; sie stehen jetzt zusammen, "
            "unter eigener \u00dcberschrift, mit den Schnitten der offenen "
            "dar\u00fcber.",
        ],
    }),
    ("1.20", {
        "en": [
            "A font in the Fonts tab now has a properties window: "
            "right-click a favourite and choose Properties, or press "
            "Alt+Enter. General says what the font is, where its files "
            "are and how big they are; Family lists every cut of it "
            "that is installed, and a double-click moves the window to "
            "that cut; Presets shows every preset the font is used by "
            "\u2014 with its manga, its character and the preset's "
            "name \u2014 and names the text types set to it.",
            "The mouse wheel no longer moves a slider or changes a "
            "dropdown while you scroll past it: it scrolls the tab, "
            "the way a wheel should. A control still answers the wheel "
            "once you have clicked into it.",
        ],
        "de": [
            "Eine Schrift im Fonts-Tab hat jetzt ein "
            "Eigenschaften-Fenster: Rechtsklick auf einen Favoriten, "
            "\u201eEigenschaften\u201c, oder Alt+Enter. "
            "\u201eAllgemein\u201c sagt, was die Schrift ist, wo ihre "
            "Dateien liegen und wie gro\u00df sie sind; "
            "\u201eFamilie\u201c listet jeden installierten Schnitt "
            "davon, und ein Doppelklick holt diesen Schnitt ins "
            "Fenster; \u201ePresets\u201c zeigt jedes Preset, das die "
            "Schrift benutzt \u2014 mit Manga, Charakter und "
            "Preset-Name \u2014 und nennt die Textarten, die auf sie "
            "gesetzt sind.",
            "Das Mausrad verstellt keinen Regler und kein Auswahlfeld "
            "mehr, wenn du daran vorbeiscrollst: Es scrollt den Tab, "
            "wie ein Mausrad soll. Angeklickt reagiert ein "
            "Bedienelement weiterhin auf das Rad.",
        ],
    }),
    ("1.19", {
        "en": [
            "Patterns are far less work to get in: load any piece of a "
            "repeating pattern as a pattern file \u2014 a screenshot, "
            "a scan, however much of it \u2014 and TypeR works out how "
            "far it repeats, shows the tile laid out side by side and "
            "offers to cut the crop down to it. The crop has to show "
            "the pattern at least twice; a file that is already one "
            "tile is used as it is. Colours and transparency are kept.",
        ],
        "de": [
            "Muster sind viel weniger Arbeit: Lade irgendein "
            "St\u00fcck eines sich wiederholenden Musters als "
            "Musterdatei \u2014 Screenshot, Scan, egal wie viel \u2014 "
            "und TypeR rechnet aus, alle wie viel Pixel es sich "
            "wiederholt, zeigt die Kachel aneinandergelegt und bietet "
            "an, den Ausschnitt darauf zu k\u00fcrzen. Der Ausschnitt "
            "muss das Muster mindestens zweimal zeigen; eine Datei, die "
            "schon eine Kachel ist, wird unver\u00e4ndert genommen. "
            "Farben und Transparenz bleiben erhalten.",
        ],
    }),
    ("1.18", {
        "en": [
            "Colouring a whole line needs no selection any more: with "
            "nothing selected, the Colour button takes the line the "
            "cursor is in. In a field with several lines only that one "
            "is taken, and Ctrl+A first colours all of them. A line "
            "colour replaces the colours of single words inside it, and "
            "Remove colour on a line clears every colour in it.",
        ],
        "de": [
            "F\u00fcr eine ganze Zeile musst du nichts mehr markieren: "
            "Ist nichts markiert, nimmt der Farbe-Knopf die Zeile, in "
            "der der Cursor steht. Bei mehreren Zeilen im Feld nur "
            "diese eine \u2014 mit Strg+A vorher alle. Eine "
            "Zeilenfarbe ersetzt die Farben einzelner W\u00f6rter "
            "darin, und \u201eFarbe entfernen\u201c auf einer Zeile "
            "r\u00e4umt alle Farben darin weg.",
        ],
    }),
    ("1.17", {
        "en": [
            "Single words can have their own colour: select a word in "
            "the active line and press Colour \u2014 the button takes "
            "the colour it shows, the arrow opens the list, a picker "
            "and Remove colour. It is written into the line as "
            "{#e03030|word}, like **bold**, so it survives saving and "
            "editing, and you can type it by hand ({red|word} works "
            "too). Outline and shadow keep their own colours, which is "
            "what keeps a coloured word readable.",
        ],
        "de": [
            "Einzelne W\u00f6rter k\u00f6nnen eine eigene Farbe "
            "haben: Wort im aktiven Textfeld markieren und auf Farbe "
            "dr\u00fccken \u2014 der Knopf nimmt die angezeigte "
            "Farbe, der Pfeil \u00f6ffnet die Liste, einen "
            "Farbw\u00e4hler und \u201eFarbe entfernen\u201c. Es "
            "steht als {#e03030|Wort} in der Zeile, wie **fett**, "
            "\u00fcberlebt also Speichern und Bearbeiten und l\u00e4sst "
            "sich auch von Hand tippen ({red|Wort} geht ebenso). Kontur "
            "und Schatten behalten ihre eigene Farbe \u2014 genau das "
            "h\u00e4lt ein farbiges Wort lesbar.",
        ],
    }),
    ("1.16", {
        "en": [
            "A Swap tab: once the cleans arrive, lift the finished "
            "typesetting off the raws onto them. Point it at the two "
            "folders, check the table \u2014 pages pair by the number "
            "in their name, and each row says what will happen before "
            "anything is written \u2014 and transfer. Only the bottom "
            "layer of each .kra is replaced; text, vectors, masks and "
            "effects are copied byte for byte. A smaller clean is "
            "refused unless you allow scaling, and a PNG per page is "
            "optional (rendered by Krita).",
        ],
        "de": [
            "Ein Swap-Reiter: Wenn die Cleans fertig sind, hebt er das "
            "fertige Typesetting von den Raws auf sie her\u00fcber. "
            "Beide Ordner angeben, Tabelle pr\u00fcfen \u2014 "
            "gepaart wird \u00fcber die Seitenzahl im Dateinamen, und "
            "jede Zeile sagt vorher, was passieren wird \u2014 dann "
            "\u00fcbertragen. Ersetzt wird nur die unterste Ebene "
            "jeder .kra; Text, Vektoren, Masken und Effekte kommen "
            "byteweise mit. Ein kleineres Clean wird abgelehnt, solange "
            "du Skalieren nicht erlaubst, und ein PNG pro Seite ist "
            "optional (von Krita gerendert).",
        ],
    }),
    ("1.15", {
        "en": [
            "The docker says when a newer TypeR has been published: a "
            "small line next to the build stamp, bottom right, linking "
            "to the project page. Looked up in the background at most "
            "once a day; nothing is sent but the request, and a failed "
            "check stays quiet. Switch it off under Setup if you would "
            "rather it did not ask.",
        ],
        "de": [
            "Der Docker sagt, wenn ein neueres TypeR ver\u00f6ffentlicht "
            "wurde: eine kleine Zeile unten rechts neben dem "
            "Build-Wert, verlinkt auf die Projektseite. Wird im "
            "Hintergrund nachgesehen, h\u00f6chstens einmal am Tag; "
            "\u00fcbertragen wird nichts au\u00dfer der Anfrage, und schl\u00e4gt "
            "sie fehl, bleibt es still. Unter Einstellungen "
            "abschaltbar.",
        ],
    }),
    ("1.14", {
        "en": [
            "The Fonts tab can preview your own text: type a line into "
            "the new \u201cPreview:\u201d field and every font in the list is "
            "drawn with it, so you can see which font suits that line "
            "rather than which one flatters its own name. Empty shows "
            "each font\u2019s name as before, and the name stays readable "
            "in grey behind the sample.",
        ],
        "de": [
            "Der Fonts-Reiter kann deinen eigenen Text zeigen: tipp eine "
            "Zeile in das neue Feld \u201eVorschau:\u201c, und jede Schrift in "
            "der Liste wird damit gezeichnet \u2014 so siehst du, welche "
            "Schrift zu dieser Zeile passt, statt welche ihren eigenen "
            "Namen gut aussehen l\u00e4sst. Leer zeigt wie bisher den Namen "
            "jeder Schrift, und der Name bleibt grau hinter der "
            "Vorschau lesbar.",
        ],
    }),
    ("1.13", {
        "en": [
            "Scripts can be loaded straight from a PDF. A two-column JP/EN "
            "table arrives already paired, and \u201cPage 3\u201d lines are picked up "
            "as page markers as usual. Text that wraps inside a table "
            "cell is joined back into one line. Pages that are scans "
            "have no text to read and say so \u2014 those need OCR first.",
        ],
        "de": [
            "Skripte lassen sich direkt aus einem PDF laden. Eine "
            "zweispaltige JP/EN-Tabelle kommt schon gepaart an, und "
            "\u201ePage 3\u201c-Zeilen werden wie gewohnt als Seitenmarken erkannt. "
            "Text, der in einer Tabellenzelle umbricht, wird wieder zu "
            "einer Zeile zusammengefasst. Seiten, die Scans sind, "
            "enthalten keinen Text und sagen das \u2014 die brauchen "
            "erst OCR.",
        ],
    }),
    ("1.12", {
        "en": [
            "Preset keybinds: give a style a key and press it when the "
            "speaker changes, instead of walking the character and preset "
            "dropdowns. The field sits under the preset list.",
            "A keybind can combine keys the way Ctrl+C does — and ordinary "
            "letters count, so A+B means hold A and press B. The order "
            "matters, so B+A is a different keybind.",
            "A for Akarie and A+B for Akarie bold can both be bound: holding "
            "A applies Akarie at once, adding B switches to the bold one.",
            "Keybinds belong to the manga, so the same few keys are free "
            "again in the next series.",
            "Google Docs scripts load again. Drive stopped letting any "
            "program read a .gdoc, so TypeR now looks the document up in the "
            "Drive client's own index, and asks for the link if that comes up "
            "empty.",
        ],
        "de": [
            "Tastenkürzel für Presets: gib einem Stil eine Taste und drück "
            "sie, wenn die sprechende Figur wechselt, statt durch die "
            "Auswahllisten zu klicken. Das Feld steht unter der Preset-Liste.",
            "Ein Kürzel kann Tasten kombinieren wie Strg+C — und normale "
            "Buchstaben zählen mit: A+B heißt A halten und B drücken. Die "
            "Reihenfolge zählt, B+A ist ein anderes Kürzel.",
            "A für Akarie und A+B für Akarie fett lassen sich beide belegen: "
            "A halten wendet sofort Akarie an, B dazu schaltet auf fett.",
            "Kürzel gehören zum Manga — in der nächsten Serie sind dieselben "
            "Tasten wieder frei.",
            "Google-Docs-Skripte laden wieder. Drive lässt eine .gdoc von "
            "keinem Programm mehr lesen, also schlägt TypeR das Dokument im "
            "lokalen Drive-Index nach — und fragt nach dem Link, wenn das "
            "nichts findet.",
        ],
    }),
    ("1.11", {
        "en": [
            "Batch tab: mark a page's bubbles, pair each with its line and "
            "fill them all in one run, each fitted with the shape TextShapR "
            "recommends. With a review mode that stops at every bubble, "
            "optional per-line font and preset overrides, and an Undo batch "
            "that removes exactly what the run created.",
            "Runs on Krita 6: the Qt binding is chosen at startup (PyQt6 on "
            "Krita 6.0+, PyQt5 on 5.x), so the same install works on both. "
            "The Setup tab shows which one was detected.",
            "Fonts are found by reading the font files themselves instead of "
            "the Windows registry, so repacked families and a family's Bold "
            "and Italic cuts are found at last — and a name that is spelled a "
            "little differently still reaches its font.",
            "TextShapR takes its line count from the bubble's shape rather "
            "than a fixed number, and ranks the candidates by how well they "
            "read.",
            "Main characters: mark the few who speak on every page and they "
            "head the character and preset dropdowns.",
            "Font bundles: favourites and presets export the actual font "
            "files alongside the JSON and install them on the other machine. "
            "Presets also export as an Excel table.",
        ],
        "de": [
            "Stapel-Reiter: die Bubbles einer Seite markieren, jeder ihre "
            "Zeile zuordnen und alle in einem Durchgang füllen — jede mit der "
            "Form, die TextShapR empfiehlt. Mit Prüfmodus, der an jeder "
            "Bubble hält, optionaler eigener Schrift und eigenem Preset pro "
            "Zeile, und einem Rückgängig, das genau die Ebenen des Durchgangs "
            "entfernt.",
            "Läuft auf Krita 6: die Qt-Anbindung wird beim Start gewählt "
            "(PyQt6 ab Krita 6.0, PyQt5 auf 5.x) — dieselbe Installation "
            "funktioniert auf beiden. Der Reiter Einstellungen zeigt, welche "
            "erkannt wurde.",
            "Schriften werden aus den Schriftdateien selbst gelesen statt aus "
            "der Windows-Registry. Dadurch werden umgepackte Familien und die "
            "Fett- und Kursiv-Schnitte einer Familie endlich gefunden — und "
            "ein leicht anders geschriebener Name findet trotzdem seine "
            "Schrift.",
            "TextShapR nimmt die Zeilenzahl aus der Form der Bubble statt aus "
            "einer festen Zahl und bewertet die Vorschläge danach, wie gut "
            "sie sich lesen.",
            "Hauptcharaktere: markier die paar, die auf jeder Seite reden — "
            "sie stehen dann oben in den Listen für Figur und Preset.",
            "Schrift-Pakete: Favoriten und Presets exportieren die "
            "Schriftdateien mit und installieren sie auf dem anderen Rechner. "
            "Presets lassen sich auch als Excel-Tabelle exportieren.",
        ],
    }),
    ("1.9", {
        "en": [
            "Fill a selection you drew yourself with a pattern or a gradient.",
            "Screentone gradients (dense to sparse) with a direction, plus "
            "diagonal, sand and sparkle screentones.",
            "TextShapR: the shape you pick stays picked — changing the size, "
            "font, colour or outline no longer silently reshapes it.",
            "Fonts tab: adjustable preview size, and a much faster list.",
        ],
        "de": [
            "Eine selbst gezogene Auswahl mit einem Muster oder Verlauf "
            "füllen.",
            "Rasterverläufe (dicht nach dünn) mit Richtung, dazu diagonale, "
            "Sand- und Funkel-Raster.",
            "TextShapR: die gewählte Form bleibt gewählt — Größe, Schrift, "
            "Farbe oder Kontur zu ändern formt sie nicht mehr stillschweigend "
            "um.",
            "Fonts-Reiter: einstellbare Vorschaugröße und eine deutlich "
            "schnellere Liste.",
        ],
    }),
    ("1.8", {
        "en": [
            "Style tab: pattern-filled and soft/blurred outlines, and a "
            "pattern fill for the text itself.",
            "Pattern generator and a pattern library: make one, name it, save "
            "it, pick it from thumbnails later.",
            "A “Missing fonts” window in Setup, listing what a script asks "
            "for that is not installed here.",
            "Fonts tab: one-click star and right-click categorise straight "
            "from the font picker.",
            "Fixed a scrambled main-tab order, including a one-time repair of "
            "an order that was already saved wrong.",
        ],
        "de": [
            "Stil-Reiter: musterfüllte und weiche Konturen, und eine "
            "Musterfüllung für den Text selbst.",
            "Mustergenerator und Musterbibliothek: eines bauen, benennen, "
            "speichern und später aus Miniaturbildern wählen.",
            "Fenster „Fehlende Schriften“ unter Einstellungen — es listet, "
            "was ein Skript verlangt und hier nicht installiert ist.",
            "Fonts-Reiter: mit einem Klick zum Favoriten machen und per "
            "Rechtsklick direkt in der Schriftauswahl einsortieren.",
            "Die durcheinandergeratene Reiter-Reihenfolge ist behoben — "
            "inklusive einmaliger Reparatur einer schon falsch gespeicherten.",
        ],
    }),
]


def parse_version(text):
    """A version as a tuple of numbers, for comparing: "1.11" -> (1, 11).

    Compared as numbers on purpose, because the scheme counts past nine:
    as text "1.9" would sort after "1.11". Anything unparsable is (), which
    compares lower than every real version.
    """
    out = []
    for part in str(text or "").strip().split("."):
        part = part.strip()
        if not part.isdigit():
            return tuple(out)
        out.append(int(part))
    return tuple(out)


def entries_since(seen, current, changelog=None):
    """The changelog entries between `seen` and `current`, newest first.

    An update that skips a version or two still gets told about all of them.
    Nothing is returned when `seen` is already at or past `current`, so the
    announcement happens exactly once per version - and `seen` being empty is
    the caller's decision to make, not this function's (see
    _whatsnew_baseline): here it simply means "has seen nothing", which shows
    everything.
    """
    lo = parse_version(seen)
    hi = parse_version(current)
    if not hi or lo >= hi:
        return []
    out = []
    for version, langs in (changelog if changelog is not None else CHANGELOG):
        v = parse_version(version)
        if lo < v <= hi:
            out.append((version, langs))
    out.sort(key=lambda e: parse_version(e[0]), reverse=True)
    return out


def lines_for(entries, lang):
    """[(version, [line, ...]), ...] in one language, falling back to English.

    A language that has not been translated yet must not turn the dialog into
    a blank box, which is the same rule the rest of the interface follows.
    """
    out = []
    for version, langs in entries:
        lines = langs.get(lang) or langs.get("en") or []
        if lines:
            out.append((version, [str(x) for x in lines]))
    return out
