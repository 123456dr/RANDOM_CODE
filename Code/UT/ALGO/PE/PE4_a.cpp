// 讀和寫分開
#include<bits/stdc++.h>
using namespace std;
#define int long long

void solve(){
    int n, m, a, b;
    cin>>n>>m>>a>>b;
    vector<string>val(n);

    for(auto &i:val){
        cin>>i;
    }
    vector<pair<int, int>>dir = {{-1, 0}, {0, 1}, {1, 0}, {0, -1}};
    vector<pair<int, int>>dirh = {{-1, -1}, {-1, 1}, {1, 1}, {1, -1}};
    for(int i=0;i<n;i++){
        for(int j=0;j<m;j++){
            if(val[i][j] == 'V'){
                for(int k=0;k<4;k++){
                    if(i + dir[k].first >=0 && i + dir[k].first < n && j + dir[k].second >=0 && j + dir[k].second < m){
                        if(val[i + dir[k].first][j + dir[k].second] == 'V')continue;
                        val[i + dir[k].first][j + dir[k].second] = '0'+a;
                    }
                }
                for(int k=0;k<4;k++){
                    if(i + dirh[k].first >=0 && i + dirh[k].first < n && j + dirh[k].second >=0 && j + dirh[k].second < m){
                        if(val[i + dirh[k].first][j + dirh[k].second] == 'V' || val[i + dirh[k].first][j + dirh[k].second] == '0'+a)continue;
                        val[i + dirh[k].first][j + dirh[k].second] = '0'+b;
                    }
                }
            }
            else if(val[i][j] == '.'){
                val[i][j] = '0';
            }
        }
    }
    for(int i=0;i<n;i++){
        for(int j=0;j<m;j++){
            cout<<val[i][j];
        }cout<<endl;
    }

}

signed main(){
    ios::sync_with_stdio(0);
    cin.tie(0);int t = 1;
    cin>>t;
    int T = t;
    while(t--)
    cout<<"Airplane #"<<T-t<<":\n", solve();
    return 0;
}