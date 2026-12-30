import json, sys
from pathlib import Path
from pptx import Presentation
import docx
D = Path("demo_data"); D.mkdir(exist_ok=True)

photo = [
 ("Photosynthesis Overview", "Photosynthesis converts light energy into chemical energy stored in glucose. Overall equation: 6CO2 + 6H2O + light -> C6H12O6 + 6O2. It occurs in chloroplasts of plant cells and in some bacteria and algae."),
 ("Chloroplast Structure", "Chloroplasts contain stacks of thylakoids called grana, surrounded by a fluid called the stroma. Thylakoid membranes hold chlorophyll and the electron transport chain. The stroma is where the Calvin cycle takes place."),
 ("Light-Dependent Reactions", "Light-dependent reactions happen in the thylakoid membranes. Chlorophyll absorbs light, water is split (photolysis) releasing O2, and energy carriers ATP and NADPH are produced. The oxygen released comes from water, not from carbon dioxide."),
 ("Calvin Cycle", "The Calvin cycle occurs in the stroma and does not need light directly, but depends on ATP and NADPH from the light reactions. The enzyme RuBisCO fixes CO2 onto RuBP. Three turns of the cycle produce one G3P molecule, which is used to build glucose."),
 ("Limiting Factors", "Rate of photosynthesis is limited by light intensity, CO2 concentration and temperature. At low light, light is limiting. At high temperatures, enzymes denature and the rate drops sharply. Chlorophyll absorbs mostly red and blue light and reflects green, which is why leaves look green."),
 ("Common Mistakes", "A common mistake is thinking plants only photosynthesize and do not respire. Plants do both: photosynthesis in light, cellular respiration all the time. Another mistake: believing the Calvin cycle happens in the dark only. It simply does not need light directly."),
]
p = Presentation()
for t, b in photo:
    s = p.slides.add_slide(p.slide_layouts[1]); s.shapes.title.text = t; s.placeholders[1].text = b
p.save(D / "Lecture1_Photosynthesis.pptx")

d = docx.Document()
d.add_heading("Cellular Respiration", 0)
for h, b in [
 ("Purpose", "Cellular respiration releases energy from glucose to make ATP. Overall equation: C6H12O6 + 6O2 -> 6CO2 + 6H2O + ATP. It occurs in all living cells, continuously."),
 ("Glycolysis", "Glycolysis takes place in the cytoplasm. One glucose molecule is split into two pyruvate molecules, giving a net gain of 2 ATP and 2 NADH. It does not require oxygen."),
 ("Krebs Cycle", "After pyruvate enters the mitochondrial matrix and is converted to acetyl-CoA, the Krebs cycle produces CO2, NADH, FADH2 and a small amount of ATP. Each glucose passes through the cycle twice."),
 ("Electron Transport Chain", "The electron transport chain is located on the inner mitochondrial membrane. NADH and FADH2 donate electrons, and a proton gradient drives ATP synthase. Oxygen is the final electron acceptor and forms water. This stage makes about 26-28 ATP, the majority of the total of roughly 30-32 ATP per glucose."),
 ("Anaerobic Respiration", "Without oxygen, cells use fermentation. Animal cells convert pyruvate into lactic acid; yeast produce ethanol and CO2. Fermentation yields only the 2 ATP from glycolysis."),
 ("Common Mistakes", "Students often say respiration is the same as breathing. Breathing is gas exchange; respiration is the chemical process in cells. Another error: saying the Krebs cycle makes most of the ATP directly. Most ATP comes from the electron transport chain."),
]:
    d.add_heading(h, 1); d.add_paragraph(b)
d.save(D / "Lecture2_Cellular_Respiration.docx")

enz = """Enzymes: Biological Catalysts

Enzymes are proteins that speed up chemical reactions by lowering the activation energy. They are not used up in the reaction. Each enzyme has an active site whose shape fits a specific substrate (lock-and-key model); the induced-fit model says the active site changes shape slightly when the substrate binds.

Factors affecting enzyme activity: temperature, pH and substrate concentration. Each enzyme has an optimum temperature and pH. Above the optimum temperature the enzyme denatures: its shape changes and the active site no longer fits the substrate. Denaturation is usually irreversible. Low temperature does not denature enzymes; it only slows molecular movement.

Substrate concentration: as substrate concentration increases the rate rises, then levels off at a maximum rate (Vmax) when all active sites are saturated.

Inhibitors: competitive inhibitors resemble the substrate and block the active site; their effect can be reduced by adding more substrate. Non-competitive inhibitors bind elsewhere (an allosteric site), change the active site shape, and cannot be overcome by adding more substrate.

Common mistakes: saying enzymes are alive (they are molecules, not living); saying enzymes are killed by heat (they are denatured); saying enzymes provide energy for the reaction (they lower activation energy and do not supply energy).
"""
(D / "Lecture3_Enzymes.txt").write_text(enz, encoding="utf-8")

(D / "course.json").write_text(json.dumps({"id": "demo-bio101", "name": "Demo: Biology 101", "items": [
 {"id": "demo-l1", "title": "Lecture 1 - Photosynthesis", "file": "Lecture1_Photosynthesis.pptx", "topic": "Photosynthesis", "week": 1, "due_in_days": None},
 {"id": "demo-l2", "title": "Lecture 2 - Cellular Respiration", "file": "Lecture2_Cellular_Respiration.docx", "topic": "Cellular Respiration", "week": 2, "due_in_days": 4},
 {"id": "demo-l3", "title": "Lecture 3 - Enzymes", "file": "Lecture3_Enzymes.txt", "topic": "Enzymes", "week": 3, "due_in_days": None}]}, indent=1))
print("ok")
