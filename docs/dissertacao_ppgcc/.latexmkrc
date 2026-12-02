# Aux e PDF sob build/; master e .bib na raiz do pacote.
$out_dir = 'build';
$aux_dir = 'build';
$emulate_aux = 1;
$bibtex_use = 2;
$max_repeat = 14;

# BibTeX a partir de build/ precisa resolver .bst e .bib em styles/ e raiz.
$ENV{'BSTINPUTS'} = './styles//:' . ($ENV{'BSTINPUTS'} // '');
$ENV{'BIBINPUTS'} = '.:./styles//:' . ($ENV{'BIBINPUTS'} // '');
$ENV{'TEXINPUTS'} = './styles//:' . ($ENV{'TEXINPUTS'} // '');
