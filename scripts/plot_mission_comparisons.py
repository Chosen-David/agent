"""Plot the reviewed metrics from pinned V4/V5 graph evidence."""
import hashlib
import json
from pathlib import Path


def comparison_figure(node, output):
    import matplotlib
    matplotlib.use('Agg')
    from matplotlib import pyplot as plt

    path, digest = node['source'].rsplit('#sha256=',1)
    data = Path(path).read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError('reviewed artifact digest changed for '+node['id'])
    values = json.loads(data)
    colors = ['#397262','#c27c41','#535c87']
    with plt.rc_context({'svg.hashsalt':digest, 'svg.fonttype':'none','axes.spines.top':False,
                         'axes.spines.right':False,'font.size':10}):
        if node['id']=='formal-paired-200':
            metrics = values['metrics']
            keys = ['persistent41-adamw-layout-mixedscalar-formal','persistent41-compute-gather-formal']
            fig,axes = plt.subplots(1,2,figsize=(9,3.1),layout='constrained')
            for ax,metric,title in zip(axes,['optimizer_ms_p50','samples_per_second'],
                                      ['Optimizer P50 (ms)','Throughput (samples/s)']):
                heights = [metrics[key][metric] for key in keys]
                bars = ax.bar(['AdamW layout','Compute-gather'],heights,color=colors[:2],width=.55)
                ax.bar_label(bars,fmt='%.3f',padding=3)
                ax.set_ylim(0,max(heights)*1.23)
                ax.set_title(title)
            fig.suptitle(f"8 H200 · {values['measured_steps']} measured steps per arm")
        elif node['id']=='full-sea-endpoint-three-arm':
            fig,ax = plt.subplots(figsize=(9,3.4),layout='constrained')
            for i,name in enumerate(['Original Pion','Full SEA','VA-11']):
                heights = [values['loss'][name]['holdout'][m] for m in ['Action','Video','Total']]
                bars = ax.bar([j+(i-1)*.24 for j in range(3)],heights,width=.22,label=name,color=colors[i])
                ax.bar_label(bars,fmt='%.3f',fontsize=8)
            ax.set_xticks(range(3),['Action','Video','Total'])
            ax.set_ylim(0,max(max(v['holdout'].values()) for v in values['loss'].values())*1.27)
            ax.set_ylabel('Holdout loss')
            ax.legend(ncols=3,loc='upper left')
            ax.set_title('Holdout at update 1000 · one trajectory per arm')
        else:
            raise ValueError('unknown comparison')
        try:
            fig.savefig(output,format='svg',metadata={'Date':None,'Description':node['id']+' sha256='+digest})
        finally:
            plt.close(fig)
    return digest
