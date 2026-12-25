"""The stalker's skull for the game's own map (TessarionAM 2026-12-25 15:32: "improve the stalker skull image"): our own drawing,
64 x 64. One byte of brightness for every dot, then one of mask; game_map.py gives it its colour.
"""
import base64
import struct
import zlib

SIZE = 64
DATA = (
    "c-rmRdsGuw8UXMCjDoSE1(#G5m99c-6`_i#ESsXp78Z?Kd|)}i@-#kB@ByJm@bHi}A`pv!2uLWJ(#S&~CcG?ZAiO~yF-8{xbqUHNfIx}_W>ejA"
    "5;8NHIlFt#p0oY_A~)xknYnlFz2A2MfZyZ45xScWoQ+Lm<mEBaV$bZ~sEY|NvI}E!xb-a^0-;dQ(NbHHm--1|AzHoUNOpO>K-@n(HX&2Q#Mq#?"
    "xnNPyHRr`>wASvdAKQ9{CZ}h?-(vQcpQ8*pCHJU1v@~-4Fiy+Qqe}Q~NNqhk+xbOlK1($4Rmt3E!_(mWc&5Yde<^NeXNLR%k(*@jdnRVpICyov"
    "WMo|0+serdGeY17DK#&C0U;s>cVlQ`e5kvLbt`x&EME}uNDRrr+1t2p2S%h45kHUSsRQRp#ZSgT=y;Qii+}M_B5tevE@meTH=@_SnuYPR!(rOw"
    "R&m#p+6Ol;EQ9ub?B_BNE=G^+ARC`<e%ey;UG!fdxnWk_OSsE}v%-ZrU5^95de+XnpLh<k3-=caUc+8q9%RusFwocAC8#Y)`^p;1M^}iaV7+wN"
    "t&xe>LlUvDfkTfz4#5eTe2E;^=d6*+rY5ERJ;KKFyVO$<J-Cz6JP7;vAlN@Ge={*G5kG0H%uNU~Q};*n+NB6y(S>iuhx)n%jg`zB7k8-pz#_p2"
    "vY#3oc=5cWp^}*t0x^OSCBjieFIPOi`03-?a%K|cpt}EtC6vmME-#Zxx}UVx{lv*lq8wBA@hrjM<mA}Mm~0yAHss?kyE_`V<s5d=y&Itr0~lA_"
    "AsL|W-EMa{{NeD_?EH%lbTy@s9W6I*3;iKG@e;)KqY7Gk#fRVhz5F<5Qu!C;((bz?{deCH=^1h7zfkuVe`t6vbeQ{ST_~IT1z8{6a_$SO+o@j%"
    "I;;D?<x~sW?UWi0bkDrw6K#K0YTlHb6h*dE_n)U%wzhnx+_Jj%?Hx=#TBY2&<wn9~Uki1=>D!WqMw04!^maLrx~RVA3Dgje)#`pJ^?r37S*6Ko"
    "RKaKZ_o_6y#KoL*gW8GCW>@l)R9d`;6%X*H&qJm0BsJos6V&{7N@Z17u261Cm&#{nWPK_>svjF0>T3n%&EoG@@suCHR5Uy>@p`1MWv%k<Q=@`C"
    "S3-GwWOi9~#iqH>xa^+(fAFit-JL18xyE&0Q^QZYL1zQ!ZWeNDihf($me54qBG)j=p|<vh82rB)&7-eh4e{R(y?*bzn$70bR7KmZ(7~<!vh-<}"
    "ARIVz2B0)F*W5d3yg+BUr9X{!E&Qy94b0wqA%Vf+)$*%(Jbq*QbFt`=KH%pI=oi;FRhJep=$W@~-HeYs@8@a=vjN#rXm?pvwM~!P1){E=uE%Ep"
    "z{?W={HyBgekw1?V`QZ&xc|}3u&KwNLat@zSMXaqMSt(^7V;I7#zQgqn-x#RtzhNfy&Zog$mhsrgd}8*S5!)FX-!L~Q1rBoOHjN*-im#(sIsbp"
    "UC2mJhzRs>G(ygPOpjc<$Ej94LVGjU9$1r^VFK6{m6km${63Qw5%A{^G-p5-F*&8x^-WFnyfQ`!`(eSI{9;ydK`uS%ir<H560qg_L$Wwr9*@U;"
    "R9;qI$|`#Bpn%DsCr7y3zK6!+%ytLUS!{M`8HZJ(xbl5wZqA+b<Vd%zYZjpK+N;bQ!m`uczRzR&eUr<G@w$_7b6;eP_x80$T4+2#SiAXHoF5RK"
    "m7(j9p0-<;M!NvG27kW6cm=xr)o``BOSmU+F)2~cE-~I#Hzp<kIB?3|bmek%Uf=lRgQ0FfKy0+0O?0HSE`{<XKsx2L;e(~<Jl<rx?Y3>e;m}KZ"
    "mX|JU(G5IH0xT_Uwwd73c|EIrdkBiI#x2#t8yhdydQUO^7ZCRBv(iK7wH=P1I7tGm9c*z1TecYBZ1-3Lq?0F(J7}XU0Jge%`I3OW<P-Rh$mEak"
    "C&+sNlCPKRR<s2Ko_Oe(GeGq9#hdy2o8f(ZiGcI5Lqt4U4`>mr><NxX-OP8nyYDi0JL*WVw<2f(m|~HE$%c&<R#p}pH<%bM`n{n1e+%sooyk`c"
    "Qc@DGke&aijS;U8emJ6>|BbNEuSZ|Hd)GlFu=U=kig?`VKDZQEavG<R@9ad%!8><p=(Gr=6#UmrHUg<D7Z-pUqX7OC0skY2BC6ol5gZ#t6>OMZ"
    "q=6`d23>uFsDlK-mr2lj2}J!E2V#ggHNH}Y#mm$(*jNx##LgePSJ?ckd1L4VVvKnuKnhl$qUuFhy-4-o2*ex)%ASbb6P3LWcJHI?FJt$YRf>1)"
    "K3>@;WB1AbNgs#Zt4u)(c280E?%2J%vbV<WRnE{BPh;iNs@p&#R^O;P|EO3!Rn<FU^^Ws$b{RG<o1e>9Ve?h<*WUzeK4HH1`8Q_&+ry$6EPO`&"
    "0EmgjGu8J$(=qgX%oOVU81*|m4Sj&(GK!9my1*nbrW`b!V+x;ueO9Dl7-ov?ku$&sWZ$4E|IA1B`I>wpvQO0HgOGiYChvmmT{QW1$bOy1(svMv"
    "4{9!g5mWF2&GknBk`F*}dV^3w$O$M4AcRyb6-@!PFawTfp!^pou>@i%m@XlruOHucy<Xls*AepGitDZhm@8NvBlAyfY(6z7===|t+5ZH*@R~6"
)


def blocks() -> list:
    """As DXT5: one bytes object for each row of blocks. Brightness is in the alpha part, the mask in green."""
    raw = zlib.decompress(base64.b85decode(DATA))
    light, mask = raw[:SIZE * SIZE], raw[SIZE * SIZE:]
    rows = []
    for y in range(0, SIZE, 4):
        out = b""
        for x in range(0, SIZE, 4):
            spots = [(y + k // 4) * SIZE + x + k % 4 for k in range(16)]
            a, g = [light[s] for s in spots], [mask[s] * 63 / 255 for s in spots]
            high, low = max(a), min(a)
            steps = [high, low] + [((7 - n) * high + n * low) / 7 for n in range(1, 7)]
            bits = sum(min(range(8), key=lambda n: abs(steps[n] - v)) << 3 * k for k, v in enumerate(a)) if high > low else 0
            top, bottom = round(max(g)), round(min(g))
            greens = [top, bottom, (2 * top + bottom) / 3, (top + 2 * bottom) / 3]
            picks = sum(min(range(4), key=lambda n: abs(greens[n] - v)) << 2 * k for k, v in enumerate(g))
            out += bytes((high, low)) + bits.to_bytes(6, "little")
            out += struct.pack("<HHI", 15 << 11 | top << 5 | 14, 15 << 11 | bottom << 5 | 14, picks)
        rows.append(out)
    return rows
